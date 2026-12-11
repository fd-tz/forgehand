"""离线 License 校验：payload_b64url.signature_b64url。

payload 示例：
  {"plugin":"java-toolkit","exp":"2027-12-31","nonce":"...","features":["pro"]}
签名对象是 payload 的原始 JSON 字节（base64url 解码后），使用官方 RSA 公钥。
"""
from __future__ import annotations

import base64
import json
from datetime import date, datetime, timezone

from . import plugin_signature


class LicenseError(ValueError):
    pass


def _b64decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def verify(token: str, plugin_id: str = "") -> dict:
    parts = str(token or "").strip().split(".")
    if len(parts) != 2:
        raise LicenseError("License 格式应为 payload.signature")
    try:
        raw = _b64decode(parts[0])
        sig = _b64decode(parts[1])
        payload = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise LicenseError("License 无法解析") from exc
    if not isinstance(payload, dict):
        raise LicenseError("License payload 必须是对象")
    plugin_signature.verify_data(raw, sig)
    want = str(payload.get("plugin") or "")
    if plugin_id and want not in ("", "*", str(plugin_id)):
        raise LicenseError("License 与插件不匹配")
    exp = str(payload.get("exp") or "")
    if exp:
        try:
            expires = date.fromisoformat(exp[:10])
        except ValueError as exc:
            raise LicenseError("License 到期日格式错误") from exc
        if expires < datetime.now(timezone.utc).date():
            raise LicenseError("License 已过期")
    return payload
