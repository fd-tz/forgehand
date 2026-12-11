"""发布版本地 API 鉴权：随机 Token + 同源 Cookie/Header 校验。"""
from __future__ import annotations

import hmac
import secrets

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def new_token() -> str:
    return secrets.token_urlsafe(32)


def cookie(token: str) -> str:
    return f"fh_auth={token}; HttpOnly; SameSite=Strict; Path=/"


def _origin_allowed(origin: str, port: int) -> bool:
    return origin in (f"http://127.0.0.1:{port}",
                      f"http://localhost:{port}")


def authorized(headers, server_address, token: str, required: bool,
               method: str = "GET") -> bool:
    """校验本地 API 请求。

    规则：
    - Token 必须匹配；
    - 带 Origin 时必须是同源；
    - 浏览器跨站请求（Sec-Fetch-Site: cross-site/same-site）一律拒绝；
    - POST/PUT/DELETE 等写操作必须能证明同源（Origin、Sec-Fetch-Site
      或 Referer 至少一个），缺省时拒绝。

    最后一条是 FH-01 的核心：浏览器跨站发起的 sendBeacon/fetch 可以不带
    Origin，不能因为“没带头”就当作同源放行。
    """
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

    port = int(server_address[1])
    origin = str(headers.get("Origin", "") or "")
    if origin and not _origin_allowed(origin, port):
        return False

    fetch_site = str(headers.get("Sec-Fetch-Site", "") or "").lower()
    if fetch_site and fetch_site not in ("same-origin", "none"):
        return False

    if method.upper() in SAFE_METHODS:
        return True

    # 浏览器不能跨站伪造自定义头；要求它比只靠 Referer 更硬。
    if str(headers.get("X-Forgehand-CSRF", "")) != "1":
        return False
    if fetch_site in ("same-origin", "none"):
        return True
    referer = str(headers.get("Referer", "") or "")
    if referer:
        base = referer.split("?", 1)[0].split("#", 1)[0]
        for prefix in (f"http://127.0.0.1:{port}/",
                       f"http://localhost:{port}/"):
            if base.startswith(prefix):
                return True
    return False


CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
       "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "object-src 'none'; frame-ancestors 'none'; base-uri 'none'")


def security_headers(handler) -> None:
    """给所有 HTTP 响应加基础安全头；页面内联脚本需要 unsafe-inline。"""
    for name, value in (
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "no-referrer"),
        ("Content-Security-Policy", CSP),
    ):
        handler.send_header(name, value)
