"""样例作品：官方源里的「装完就能玩」清单与只读文件服务。

作品是纯静态 HTML（离线可开），带一份 sample.json 回放；
主包不执行任何作品代码，只在独立窗口里打开它。
"""
from __future__ import annotations

import json
from pathlib import Path

from ..core import runtime

TYPES = {".html": "text/html; charset=utf-8", ".js": "application/javascript",
         ".css": "text/css", ".json": "application/json", ".png": "image/png",
         ".jpg": "image/jpeg", ".svg": "image/svg+xml"}


def base() -> Path:
    for candidate in (runtime.resource_path("src", "ui", "samples"),
                      runtime.app_root() / "src" / "ui" / "samples"):
        if candidate.is_dir():
            return candidate
    return Path("src/ui/samples")


def listing() -> list[dict]:
    result: list[dict] = []
    root = base()
    if not root.is_dir():
        return result
    for folder in sorted(root.iterdir()):
        manifest = folder / "sample.json"
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        result.append({
            "id": str(data.get("id") or folder.name),
            "title": str(data.get("title") or folder.name),
            "summary": str(data.get("summary") or ""),
            "publisher": str(data.get("publisher") or "official"),
            "entry": str(data.get("entry") or "index.html"),
            "edit_hint": str(data.get("edit_hint") or ""),
            "replay": data.get("replay") or [],
        })
    return result


def _folder(sample_id: str) -> Path:
    safe = str(sample_id or "").replace("\\", "/").strip("/")
    if not safe or "/" in safe or ".." in safe:
        raise ValueError("非法样例 id")
    folder = base() / safe
    if not folder.is_dir():
        raise ValueError(f"样例不存在: {sample_id}")
    return folder


def file(sample_id: str, rel: str) -> tuple[bytes, str]:
    folder = _folder(sample_id)
    safe = str(rel or "").replace("\\", "/").lstrip("/")
    if not safe or ".." in safe.split("/"):
        raise ValueError("非法样例文件")
    suffix = Path(safe).suffix.lower()
    if suffix not in TYPES:
        raise ValueError("样例只允许静态文件")
    target = folder / safe
    if not target.is_file():
        raise ValueError("样例文件不存在")
    return target.read_bytes(), TYPES[suffix]
