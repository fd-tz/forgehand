"""计算插件包摘要（与 plugin_signature.package_digest 完全一致）。

用法：python packaging/plugin_digest.py <插件目录> [输出文件]
不指定输出文件时，把 32 字节 SHA-256 原样写到 stdout。
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path


def digest(folder: Path) -> bytes:
    h = hashlib.sha256()
    for item in sorted(Path(folder).rglob("*")):
        if not item.is_file() or item.name == "signature.sig":
            continue
        h.update(item.relative_to(folder).as_posix().encode("utf-8"))
        h.update(b"\0")
        h.update(item.read_bytes())
        h.update(b"\0")
    return h.digest()


def main() -> int:
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        return 2
    raw = digest(Path(sys.argv[1]))
    if len(sys.argv) == 3:
        Path(sys.argv[2]).write_bytes(raw)
        print(f"已写入 {sys.argv[2]}")
    else:
        sys.stdout.buffer.write(raw)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
