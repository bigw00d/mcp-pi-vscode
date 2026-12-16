"""Minimal single-user OAuth 2.1 authorization server for the Raspberry Pi MCP server.

- One pre-registered public client (PKCE, no client secret) whose redirect URIs are
  Claude's OAuth callbacks. Dynamic client registration is disabled.
- The /authorize step shows a password page (/login). Only the owner knows the password.
- Access tokens: 1 hour. Refresh tokens: 30 days, rotated on every use.
- Tokens are stored only as SHA-256 hashes in state/tokens.json (mode 600).
- 5 wrong passwords lock the login page for 15 minutes.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import secrets
import time
from pathlib import Path

from pydantic import AnyUrl
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

ACCESS_TTL = 60 * 60  # 1 hour
REFRESH_TTL = 30 * 24 * 60 * 60  # 30 days
CODE_TTL = 5 * 60  # 5 minutes
LOGIN_TTL = 10 * 60  # 10 minutes
MAX_FAILS = 5
LOCK_SECONDS = 15 * 60
SUBJECT = "owner"


def _load_secrets(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip()
    return values


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _page(body: str, status: int = 200) -> HTMLResponse:
    doc = f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>mcp-pi login</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 420px; margin: 48px auto; padding: 0 16px; }}
input, button {{ font-size: 16px; padding: 10px; width: 100%; box-sizing: border-box; margin-top: 8px; }}
.err {{ color: #b00020; }}
</style></head><body>{body}</body></html>"""
    return HTMLResponse(
        doc,
        status_code=status,
        headers={
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self' https://claude.ai https://claude.com; frame-ancestors 'none'",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


class PiOAuthProvider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    def __init__(
        self,
        secrets_path: Path,
        state_path: Path,
        issuer_url: str,
        resource_url: str,
        redirect_uris: list[str],
        scope: str = "mcp",
    ) -> None:
        s = _load_secrets(secrets_path)
        self.client = OAuthClientInformationFull(
            client_id=s["CLIENT_ID"],
            client_secret=None,
            token_endpoint_auth_method="none",
            redirect_uris=[AnyUrl(u) for u in redirect_uris],
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            scope=scope,
            client_name="Claude",
        )
        self._salt = bytes.fromhex(s["PASSWORD_SALT"])
        self._pw_hash = bytes.fromhex(s["PASSWORD_HASH"])
        self.issuer = issuer_url.rstrip("/")
        self.resource = resource_url
        self.scope = scope
        self.state_path = state_path
        self.state_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.pending: dict[str, tuple[float, AuthorizationParams]] = {}
        self.codes: dict[str, AuthorizationCode] = {}
        self._fails = 0
        self._locked_until = 0.0
        self.access: dict[str, dict] = {}
        self.refresh: dict[str, dict] = {}
        self._load_state()

    # ----- persistence -----
    def _load_state(self) -> None:
        try:
            data = json.loads(self.state_path.read_text())
        except FileNotFoundError:
            data = {}
        self.access = data.get("access", {})
        self.refresh = data.get("refresh", {})

    def _save_state(self) -> None:
        now = time.time()
        self.access = {k: v for k, v in self.access.items() if v["expires_at"] > now}
        self.refresh = {k: v for k, v in self.refresh.items() if v["expires_at"] > now}
        tmp = self.state_path.with_suffix(".tmp")
        old_umask = os.umask(0o077)
        try:
            tmp.write_text(json.dumps({"access": self.access, "refresh": self.refresh}))
        finally:
            os.umask(old_umask)
        tmp.replace(self.state_path)

    def _gc(self) -> None:
        now = time.time()
        self.pending = {k: v for k, v in self.pending.items() if v[0] > now}
        self.codes = {k: v for k, v in self.codes.items() if v.expires_at > now}

    # ----- OAuthAuthorizationServerProvider -----
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        if hmac.compare_digest(client_id.encode(), self.client.client_id.encode()):
            return self.client
        return None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        raise NotImplementedError("Dynamic client registration is disabled.")

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        self._gc()
        login_id = secrets.token_urlsafe(24)
        self.pending[login_id] = (time.time() + LOGIN_TTL, params)
        return f"{self.issuer}/login?id={login_id}"

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        self._gc()
        code = self.codes.get(authorization_code)
        if code is None or code.client_id != client.client_id:
            return None
        return code

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        if self.codes.pop(authorization_code.code, None) is None:
            raise TokenError(error="invalid_grant", error_description="authorization code already used")
        return self._issue(client.client_id, authorization_code.scopes)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        r = self.refresh.get(_h(refresh_token))
        if not r or r["client_id"] != client.client_id or r["expires_at"] < time.time():
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=r["client_id"],
            scopes=r["scopes"],
            expires_at=r["expires_at"],
            resource=self.resource,
            subject=SUBJECT,
        )

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        rh = _h(refresh_token.token)
        if self.refresh.pop(rh, None) is None:
            raise TokenError(error="invalid_grant", error_description="refresh token is invalid")
        # rotate: drop access tokens issued with the old refresh token
        self.access = {k: v for k, v in self.access.items() if v.get("refresh") != rh}
        use = scopes or refresh_token.scopes
        if not set(use) <= set(refresh_token.scopes):
            self._save_state()
            raise TokenError(error="invalid_scope", error_description="requested scope exceeds the original grant")
        return self._issue(client.client_id, use)

    async def load_access_token(self, token: str) -> AccessToken | None:
        a = self.access.get(_h(token))
        if not a or a["expires_at"] < time.time():
            return None
        return AccessToken(
            token=token,
            client_id=a["client_id"],
            scopes=a["scopes"],
            expires_at=a["expires_at"],
            resource=self.resource,
            subject=SUBJECT,
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        th = _h(token.token)
        if th in self.access:
            rh = self.access.pop(th).get("refresh")
            if rh:
                self.refresh.pop(rh, None)
        elif th in self.refresh:
            self.refresh.pop(th, None)
            self.access = {k: v for k, v in self.access.items() if v.get("refresh") != th}
        self._save_state()

    def _issue(self, client_id: str, scopes: list[str]) -> OAuthToken:
        now = int(time.time())
        at = secrets.token_urlsafe(32)
        rt = secrets.token_urlsafe(48)
        self.access[_h(at)] = {"client_id": client_id, "scopes": scopes, "expires_at": now + ACCESS_TTL, "refresh": _h(rt)}
        self.refresh[_h(rt)] = {"client_id": client_id, "scopes": scopes, "expires_at": now + REFRESH_TTL}
        self._save_state()
        return OAuthToken(
            access_token=at,
            token_type="Bearer",
            expires_in=ACCESS_TTL,
            refresh_token=rt,
            scope=" ".join(scopes),
        )

    # ----- /login page -----
    def _form(self, login_id: str, error: str = "", status: int = 200) -> HTMLResponse:
        err = f'<p class="err">{html.escape(error)}</p>' if error else ""
        body = f"""<h2>mcp-pi への接続</h2>
<p>Claude が、ラズパイ（mcp-pi）のツールへのアクセスを求めています。許可する場合は、パスワードを入力してください。</p>
{err}
<form method="post" action="/login">
<input type="hidden" name="id" value="{html.escape(login_id)}">
<input type="password" name="password" autocomplete="current-password" placeholder="パスワード" required autofocus>
<button type="submit">許可する</button>
</form>"""
        return _page(body, status)

    async def login(self, request: Request) -> Response:
        self._gc()
        if request.method == "POST":
            form = await request.form()
            login_id = str(form.get("id", ""))
            password = str(form.get("password", ""))
        else:
            login_id = request.query_params.get("id", "")
            password = ""

        entry = self.pending.get(login_id)
        if entry is None:
            return _page("<p>このリンクは無効か、有効期限が切れています。Claude からもう一度接続してください。</p>", 400)
        if request.method == "GET":
            return self._form(login_id)

        now = time.time()
        if now < self._locked_until:
            return _page("<p>パスワードの入力ミスが続いたため、しばらくロックしています。15分ほど待ってから、Claude からもう一度接続してください。</p>", 429)

        attempt = hashlib.scrypt(password.encode(), salt=self._salt, n=2**14, r=8, p=1, dklen=32)
        if not hmac.compare_digest(attempt, self._pw_hash):
            self._fails += 1
            if self._fails >= MAX_FAILS:
                self._fails = 0
                self._locked_until = now + LOCK_SECONDS
            return self._form(login_id, "パスワードが違います。", 401)

        self._fails = 0
        _, params = self.pending.pop(login_id)
        code = secrets.token_urlsafe(32)
        self.codes[code] = AuthorizationCode(
            code=code,
            scopes=params.scopes or [self.scope],
            expires_at=now + CODE_TTL,
            client_id=self.client.client_id,
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource or self.resource,
            subject=SUBJECT,
        )
        target = construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state, iss=self.issuer)
        return RedirectResponse(target, status_code=302, headers={"Cache-Control": "no-store"})
