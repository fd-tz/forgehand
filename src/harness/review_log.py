"""审核报告落盘：Reviewer 的 verdict/coverage/findings 不只在内存里。"""
from __future__ import annotations

import json
import time
from pathlib import Path


def _path(root: Path, task_id: str) -> Path:
    safe = "".join(c for c in str(task_id or "unknown") if c.isalnum() or c in "-_")
    return Path(root) / ".harness" / "reviews" / f"{safe or 'unknown'}.json"


def write(root: Path, task, result, verify_output: str = "") -> dict:
    data = result.to_dict() if hasattr(result, "to_dict") else dict(result)
    data.update({"task_id": getattr(task, "id", ""),
                 "title": getattr(task, "title", ""),
                 "verified_at": time.time(),
                 "verify_output": str(verify_output or "")[-4000:]})
    path = _path(root, getattr(task, "id", ""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def load(root: Path, task_id: str) -> dict | None:
    try:
        return json.loads(_path(root, task_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
