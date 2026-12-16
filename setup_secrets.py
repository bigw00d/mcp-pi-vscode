"""Create ~/mcp-server/secrets.env (OAuth client ID and login password hash).

Usage:
    .venv/bin/python setup_secrets.py          # first time
    .venv/bin/python setup_secrets.py --force  # change the password / client ID
"""
import getpass
import hashlib
import os
import secrets
import sys
from pathlib import Path

SECRETS_PATH = Path(__file__).resolve().parent / "secrets.env"


def main() -> int:
    if SECRETS_PATH.exists() and "--force" not in sys.argv:
        print(f"{SECRETS_PATH} already exists. Use --force to recreate it.")
        return 1

    while True:
        pw = getpass.getpass("Login password for the MCP server (12+ characters): ")
        if len(pw) < 12:
            print("Too short. Use at least 12 characters.")
            continue
        if pw != getpass.getpass("Retype password: "):
            print("Passwords do not match. Try again.")
            continue
        break

    salt = secrets.token_bytes(16)
    pw_hash = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    client_id = "mcp-pi-" + secrets.token_hex(8)

    content = (
        f"CLIENT_ID={client_id}\n"
        f"PASSWORD_SALT={salt.hex()}\n"
        f"PASSWORD_HASH={pw_hash.hex()}\n"
    )
    old_umask = os.umask(0o077)
    try:
        SECRETS_PATH.write_text(content)
    finally:
        os.umask(old_umask)
    os.chmod(SECRETS_PATH, 0o600)

    print()
    print(f"Saved: {SECRETS_PATH} (mode 600)")
    print(f"OAuth Client ID: {client_id}")
    print("Enter this Client ID in Claude's custom connector settings. Leave the client secret blank.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
