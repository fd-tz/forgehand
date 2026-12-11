"""签市场索引：python packaging/sign_market.py plugins_market.json"""
from __future__ import annotations

import base64
import hashlib
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, utils

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sign_plugin


def main() -> int:
    if len(sys.argv) != 2:
        print("用法: python packaging/sign_market.py <plugins_market.json>")
        return 2
    index = Path(sys.argv[1]).resolve()
    raw = index.read_bytes()
    key = sign_plugin.load_key()
    sig = key.sign(hashlib.sha256(raw).digest(), padding.PKCS1v15(),
                   utils.Prehashed(hashes.SHA256()))
    index.with_suffix(".sig").write_text(base64.b64encode(sig).decode("ascii"),
                                         encoding="ascii")
    print("已签名:", index.with_suffix(".sig"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
