"""大文件分段读取：按行窗口 + 全文 version + 行号偏移。

只读不改写；写入仍是单写者、整文件原子重命名。
"""
from __future__ import annotations

import hashlib

MAX_READ = 16 * 1024 * 1024
LARGE_CHARS = 1_500_000


def _text(server, rel: str) -> str:
    target = server.safe_path(rel)
    if not target.is_file():
        raise ValueError("文件不存在")
    if target.stat().st_size > MAX_READ:
        raise ValueError("文件过大（>16MB），请分段查看")
    return target.read_text(encoding="utf-8", errors="replace")


def info(server, rel: str) -> dict:
    text = _text(server, rel)
    lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
    return {"size": len(text), "lines": lines,
            "version": hashlib.sha256(text.encode("utf-8")).hexdigest()[:12],
            "large": len(text) > LARGE_CHARS}


def window(server, rel: str, start: int = 1, end: int = 0,
           version: str = "") -> dict:
    text = _text(server, rel)
    full_version = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    if version and version != full_version:
        raise ValueError(f"版本冲突：{version} != {full_version}，请重新加载")
    lines = text.splitlines(keepends=True)
    total = len(lines)
    start = max(1, min(int(start or 1), total or 1))
    end = total if not end else min(total, int(end))
    if end < start:
        raise ValueError("end 不能小于 start")
    return {"content": "".join(lines[start - 1:end]), "start": start,
            "end": end, "lines": total, "version": full_version,
            "has_more": end < total}
