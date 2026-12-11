"""官方插件包 RSA 验签：PKCS#1 v1.5 + SHA-256，纯标准库。

签名对象 = 包内除 signature.sig 外全部文件的相对路径 + 内容（按路径排序）。
内置公钥只用于验证；私钥不随发布包分发。
"""
from __future__ import annotations

import hashlib
import hmac
from pathlib import Path

PUBLIC_N = int("e9ad809d05380838042b63e74fd3e6d75db2d5d8018e820d201bd3141de5b18769a1d37264ed83750af0cc738a08ecc45806b364a6af9e2d6ebaec7d35fd6c7fd4ea54cda048184dfcc3d862a14efa552725c138ee44247e86a4dfb6329075b48e21a8a4049bf593cd621b48efb064b954b489f732e62d3fa9a3d4e82b1f46112ef714014e291e208eddbcb8e5167e7e5d85525ec2d39a9e857822727b900cf50616156938182c92d9cded69023c7849520ab549ded1383dea8287d2b1341867cdec360ce86fb9aa743e144b43c8efbad7a7683f47f2e614b7230e5774c2136714495f400f9ce1dac3bf838f32ad45811b53aca9fef35e9480dee874683f350d00b01798fdcf9c8db1ba17529f626bb271018c45657b5adcdf1b89c7856b4f20c0cbc489ad45e014d35959a4c87ba83f51baebadd5069f63fe9ec971d5ec929377e1d37016622aafb2a317d59e9b387eefabcfa3cb8c5803583c1e0c73f09a25a535712c58b040a57d632b188f66c45bc05d67ceffd54a34af422942db9d33744cd5a3c5af2e6bb0cd8436a0463b1bf601d134f728e060adf235d66f27de3d70ad90bcf89a1ae04fcc746c9d60cedcbcacbbb5e5ca0e438ad550cf5a65df4bc0494b4331671844e95bdfe946b40497662e34125111ed9848c04823638f4716f8201265c2c88506271d896559725e9205ecfd5901aa4cb241010a93cfa7f8cf61", 16)
PUBLIC_E = 65537
KEY_BYTES = (PUBLIC_N.bit_length() + 7) // 8
SHA256_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def package_digest(folder: Path) -> bytes:
    h = hashlib.sha256()
    for item in sorted(Path(folder).rglob("*")):
        if not item.is_file() or item.name in ("signature.sig", ".installed.json"):
            continue
        h.update(item.relative_to(folder).as_posix().encode("utf-8"))
        h.update(b"\0")
        h.update(item.read_bytes())
        h.update(b"\0")
    return h.digest()


def verify_digest(digest: bytes, raw: bytes) -> bool:
    """验证 RSA PKCS#1 v1.5/SHA-256 签名（输入为 32 字节摘要）。"""
    if len(raw) != KEY_BYTES:
        raise ValueError("签名长度不正确")
    if KEY_BYTES < 256 or PUBLIC_E < 3 or PUBLIC_E % 2 == 0:
        raise ValueError("内置公钥参数不安全")
    signature = int.from_bytes(raw, "big")
    if signature <= 1 or signature >= PUBLIC_N:
        raise ValueError("签名数值越界")
    em = pow(signature, PUBLIC_E, PUBLIC_N).to_bytes(KEY_BYTES, "big")
    t = SHA256_DIGEST_INFO + digest
    ps_len = KEY_BYTES - len(t) - 3
    if ps_len < 8:
        raise ValueError("签名填充长度不足")
    expected = b"\x00\x01" + b"\xff" * ps_len + b"\x00" + t
    if not hmac.compare_digest(em, expected):
        raise ValueError("签名校验失败：官方包被篡改或伪造")
    return True


def verify_data(data: bytes, raw: bytes) -> bool:
    """验证任意字节流的官方签名（市场 JSON/License 复用）。"""
    return verify_digest(hashlib.sha256(data).digest(), raw)


def verify(folder: Path) -> bool:
    """无签名返回 False；有签名但无效抛 ValueError。"""
    sig_path = Path(folder) / "signature.sig"
    if not sig_path.is_file():
        return False
    return verify_digest(package_digest(folder), sig_path.read_bytes())
