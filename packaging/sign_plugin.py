"""官方插件签名工具：用离线私钥给插件目录写入 signature.sig。

用法：
    python packaging/sign_plugin.py <插件目录>

私钥默认从 ~/.forgehand/official_private_key.json 读取，绝不随发布包分发。
签名对象与 src/harness/plugin_signature.py 完全一致：
包内除 signature.sig 外全部文件的相对路径 + 内容，按路径排序。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")
KEY_FILE = Path.home() / ".forgehand" / "official_private_key.json"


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


def sign(folder: Path, key_file: Path = KEY_FILE) -> Path:
    key = json.loads(key_file.read_text(encoding="utf-8"))
    n, d = int(key["n"], 16), int(key["d"], 16)
    size = (n.bit_length() + 7) // 8
    digest = package_digest(folder)
    t = PREFIX + digest
    em = b"\x00\x01" + b"\xff" * (size - len(t) - 3) + b"\x00" + t
    sig = pow(int.from_bytes(em, "big"), d, n).to_bytes(size, "big")
    target = Path(folder) / "signature.sig"
    target.write_bytes(sig)
    return target


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python packaging/sign_plugin.py <插件目录>")
        return 2
    folder = Path(sys.argv[1]).resolve()
    if not (folder / "manifest.json").is_file():
        print("目录里没有 manifest.json")
        return 2
    target = sign(folder)
    print(f"已签名: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
