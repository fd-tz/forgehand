"""官方插件签名工具：用离线私钥给插件目录写入 signature.sig。

私钥是**带口令的 PKCS#8 PEM**，默认 ~/.forgehand/official_private_key.pem。
口令来源依次为：
  1. 环境变量 FORGEHAND_SIGNING_PASSPHRASE（CI/临时签名）
  2. Windows Credential Manager（keyring: forgehand-signing/official）
  3. ~/.forgehand/signing_passphrase.dpapi（当前 Windows 用户 DPAPI）
  4. 交互输入

用法：
    python packaging/sign_plugin.py <插件目录>
    python packaging/sign_plugin.py --fingerprint
    python packaging/sign_plugin.py --show-passphrase

签名对象与 src/harness/plugin_signature.py 一致：包内除 signature.sig
外全部文件的相对路径 + 内容，按路径排序。
"""
from __future__ import annotations

import base64
import getpass
import hashlib
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, utils

KEY_FILE = Path.home() / ".forgehand" / "official_private_key.pem"
PASSPHRASE_DPAPI = Path.home() / ".forgehand" / "signing_passphrase.dpapi"
KEYRING_SERVICE = "forgehand-signing"
KEYRING_USER = "official"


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


def get_passphrase() -> str:
    env = os.environ.get("FORGEHAND_SIGNING_PASSPHRASE")
    if env:
        return env
    try:
        import keyring
        found = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
        if found:
            return found
    except Exception:
        pass
    if PASSPHRASE_DPAPI.is_file() and os.name == "nt":
        try:
            import sys as _sys
            _sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            from src.core.config import _dpapi
            return _dpapi(PASSPHRASE_DPAPI.read_bytes(), False).decode("utf-8")
        except Exception:
            pass
    return getpass.getpass("签名口令: ")


def load_key(key_file: Path = KEY_FILE):
    if not key_file.is_file():
        raise SystemExit(f"找不到私钥: {key_file}")
    raw = key_file.read_bytes()
    if b"ENCRYPTED PRIVATE KEY" not in raw:
        raise SystemExit("拒绝未加密私钥：请使用带口令的 PKCS#8 PEM")
    return serialization.load_pem_private_key(raw, password=get_passphrase().encode("utf-8"))


def sign(folder: Path, key_file: Path = KEY_FILE) -> Path:
    key = load_key(key_file)
    size = (key.key_size + 7) // 8
    digest = package_digest(folder)
    sig = key.sign(digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
    if len(sig) != size:
        raise SystemExit("签名长度异常")
    target = Path(folder) / "signature.sig"
    target.write_bytes(sig)
    return target


def fingerprint(key_file: Path = KEY_FILE) -> str:
    key = load_key(key_file)
    der = key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return "SHA256:" + base64.b64encode(hashlib.sha256(der).digest()).decode("ascii")


def show_passphrase() -> int:
    print(get_passphrase())
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args == ["--fingerprint"]:
        print(fingerprint())
        return 0
    if args == ["--show-passphrase"]:
        return show_passphrase()
    if len(args) != 1:
        print("用法: python packaging/sign_plugin.py <插件目录>")
        print("      python packaging/sign_plugin.py --fingerprint")
        print("      python packaging/sign_plugin.py --show-passphrase")
        return 2
    folder = Path(args[0]).resolve()
    if not (folder / "manifest.json").is_file():
        print("目录里没有 manifest.json")
        return 2
    target = sign(folder)
    print(f"已签名: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
