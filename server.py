"""Raspberry Pi MCP server (shared folder tools + OAuth login).

Settings are read from environment variables (see config.env.example):
    MCP_PUBLIC_URL  Public base URL via Tailscale Funnel, e.g. https://mcp-pi.tailxxxxxx.ts.net (required)
    MCP_SHARED_DIR  Shared folder the tools read (default: ~/shared)
    MCP_HOST        Listen address (default: 127.0.0.1)
    MCP_PORT        Listen port (default: 8000)

Local run:
    set -a && . ./config.env && set +a && .venv/bin/python server.py
Under systemd, config.env is loaded with EnvironmentFile=.
"""
import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from starlette.routing import Route

import mcp.server.auth.routes as auth_routes
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from auth_provider import PiOAuthProvider

BASE_DIR = Path(__file__).resolve().parent

PUBLIC_BASE = os.environ.get("MCP_PUBLIC_URL", "").strip().rstrip("/")
if not PUBLIC_BASE:
    sys.exit("MCP_PUBLIC_URL is not set. Create config.env from config.env.example and load it (see docs/SETUP.md 6-2).")
_parsed = urlparse(PUBLIC_BASE)
if _parsed.scheme != "https" or not _parsed.hostname or _parsed.path not in ("", "/"):
    sys.exit(f"MCP_PUBLIC_URL must look like https://mcp-pi.tailxxxxxx.ts.net (no /mcp at the end): {PUBLIC_BASE!r}")
PUBLIC_HOST = _parsed.hostname
RESOURCE_URL = f"{PUBLIC_BASE}/mcp"
SCOPE = "mcp"

LISTEN_HOST = os.environ.get("MCP_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("MCP_PORT", "8000"))

SHARED_DIR = Path(os.environ.get("MCP_SHARED_DIR", "~/shared")).expanduser().resolve()
if not SHARED_DIR.is_dir():
    sys.exit(f"Shared folder not found: {SHARED_DIR} (set MCP_SHARED_DIR in config.env)")
ALLOWED_EXT = {".txt", ".md", ".csv", ".log", ".json"}
MAX_BYTES = 1024 * 1024  # 1 MB

# Advertise "none" (public client + PKCE) as a token endpoint auth method as well.
_orig_build_metadata = auth_routes.build_metadata


def _build_metadata(*args, **kwargs):
    md = _orig_build_metadata(*args, **kwargs)
    md.token_endpoint_auth_methods_supported = ["none"]
    return md


auth_routes.build_metadata = _build_metadata

provider = PiOAuthProvider(
    secrets_path=BASE_DIR / "secrets.env",
    state_path=BASE_DIR / "state" / "tokens.json",
    issuer_url=PUBLIC_BASE,
    resource_url=RESOURCE_URL,
    redirect_uris=[
        "https://claude.ai/api/mcp/auth_callback",
        "https://claude.com/api/mcp/auth_callback",
    ],
    scope=SCOPE,
)

mcp = MCPServer(
    "mcp-pi",
    instructions="Tools on the user's Raspberry Pi: read text files in the shared folder.",
    version="0.2.0",
    auth_server_provider=provider,
    auth=AuthSettings(
        issuer_url=PUBLIC_BASE,
        resource_server_url=RESOURCE_URL,
        required_scopes=[SCOPE],
        client_registration_options=ClientRegistrationOptions(
            enabled=False, valid_scopes=[SCOPE], default_scopes=[SCOPE]
        ),
        revocation_options=RevocationOptions(enabled=True),
        validate_token_resource=True,
    ),
)


def _safe_path(rel: str) -> Path:
    """Resolve a path and make sure it stays inside SHARED_DIR."""
    p = (SHARED_DIR / rel).resolve()
    if p != SHARED_DIR and not p.is_relative_to(SHARED_DIR):
        raise ValueError("Access outside the shared folder is not allowed.")
    return p


@mcp.tool()
def list_shared_files(subdir: str = "") -> str:
    """List files in the shared folder (or a subfolder of it). Returns name, size and modified time."""
    base = _safe_path(subdir)
    if not base.is_dir():
        raise ValueError(f"Not a folder: {subdir!r}")
    lines = []
    for p in sorted(base.iterdir()):
        if p.name.startswith("."):
            continue
        rel = p.relative_to(SHARED_DIR).as_posix()
        if p.is_dir():
            lines.append(f"[DIR]  {rel}/")
        elif p.is_file():
            st = p.stat()
            mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            lines.append(f"[FILE] {rel}  ({st.st_size} bytes, {mtime})")
    return "\n".join(lines) if lines else "(empty)"


@mcp.tool()
def read_shared_file(path: str) -> str:
    """Read a text file (.txt .md .csv .log .json, up to 1 MB) from the shared folder. `path` is relative to the shared folder."""
    p = _safe_path(path)
    if not p.is_file():
        raise ValueError(f"File not found: {path!r}")
    if p.suffix.lower() not in ALLOWED_EXT:
        raise ValueError(f"File type not allowed: {p.suffix}")
    if p.stat().st_size > MAX_BYTES:
        raise ValueError("File is larger than 1 MB.")
    data = p.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp932", errors="replace")
    return text.replace("\r\n", "\n")


app = mcp.streamable_http_app(
    transport_security=TransportSecuritySettings(
        allowed_hosts=[PUBLIC_HOST, f"{PUBLIC_HOST}:*", "127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*"],
        allowed_origins=[PUBLIC_BASE, "https://claude.ai", "https://claude.com"],
    ),
)
app.router.routes.insert(0, Route("/login", endpoint=provider.login, methods=["GET", "POST"]))

if __name__ == "__main__":
    uvicorn.run(app, host=LISTEN_HOST, port=LISTEN_PORT, proxy_headers=False, server_header=False)
