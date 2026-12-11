"""官方插件包 RSA 验签：PKCS#1 v1.5 + SHA-256，纯标准库。

签名对象 = 包内除 signature.sig 外全部文件的相对路径 + 内容（按路径排序）。
内置公钥只用于验证；私钥不随发布包分发。
"""
from __future__ import annotations

import hashlib
import hmac
from pathlib import Path

PUBLIC_N = int("a133f535f66e2ceaf4e8e6c4719a66e1087fc095c8793479257e08c7adb9c6b1a7bb89d4a5c46c0d10f24b0cd4deee910f062eb3536dcfd18dbdba5c5bb2c60102a7801e5f1b367aba519e0d67b9d812ae2ffe053c915d318699588011730076e7754aa9ac550623e08e72f88bd429fd2191c13bf5bdcda1e28fedd038e1fe9f59abfa4a8101903c39a154db2dda4de3286726647d7419f9fbd2d0cde6486eed928dd8882d48bcfd2c357ed51f142370741a59308a27ba8393090ba21b4c3de06c7d4088a6ec16e40b46775e85b0bab40d5ead9c97517a25abad4822055258bdca2075b302443bffce4fa2363d112a4d324dc3387d18bcb236ea1a50d4b5d4c5", 16)
PUBLIC_E = 65537
KEY_BYTES = (PUBLIC_N.bit_length() + 7) // 8
SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def package_digest(folder: Path) -> bytes:
    h = hashlib.sha256()
    for item in sorted(Path(folder).rglob("*")):
        if not item.is_file() or item.name == "signature.sig":
            continue
        h.update(item.relative_to(folder).as_posix().encode("utf-8"))
        h.update(b"\0")
        h.update(item.read_bytes())
        h.update(b"\0")
    return h.digest()


def verify(folder: Path) -> bool:
    """无签名返回 False；有签名但无效抛 ValueError。"""
    sig_path = Path(folder) / "signature.sig"
    if not sig_path.is_file():
        return False
    raw = sig_path.read_bytes()
    if len(raw) != KEY_BYTES:
        raise ValueError("签名长度不正确")
    if KEY_BYTES < 256 or PUBLIC_E < 3 or PUBLIC_E % 2 == 0:
        raise ValueError("内置公钥参数不安全")
    signature = int.from_bytes(raw, "big")
    if signature <= 1 or signature >= PUBLIC_N:
        raise ValueError("签名数值越界")
    em = pow(signature, PUBLIC_E, PUBLIC_N).to_bytes(KEY_BYTES, "big")
    t = SHA256_DIGEST_INFO + package_digest(folder)
    ps_len = KEY_BYTES - len(t) - 3
    if ps_len < 8:
        raise ValueError("签名填充长度不足")
    expected = b"\x00\x01" + b"\xff" * ps_len + b"\x00" + t
    if not hmac.compare_digest(em, expected):
        raise ValueError("签名校验失败：官方包被篡改或伪造")
    return True
