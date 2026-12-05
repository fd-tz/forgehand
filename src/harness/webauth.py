"""发布版本地 API 鉴权：随机 Token + 同源 Cookie/Header 校验。"""
from __future__ import annotations

import hmac
import secrets


def new_token() -> str:
    return secrets.token_urlsafe(32)


def cookie(token: str) -> str:
    return f"fh_auth={token}; HttpOnly; SameSite=Strict; Path=/"


def authorized(headers, server_address, token: str, required: bool) -> bool:
    if not required:
        return True
    found = ""
    for part in str(headers.get("Cookie", "")).split(";"):
        key, _, value = part.strip().partition("=")
        if key == "fh_auth":
            found = value
    found = found or str(headers.get("X-Forgehand-Token", ""))
    if not found or not hmac.compare_digest(found, token):
        return False
    origin = str(headers.get("Origin", ""))
    if origin:
        port = server_address[1]
        if origin not in (f"http://127.0.0.1:{port}",
                          f"http://localhost:{port}"):
            return False
    return True
