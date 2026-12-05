"""链外插件事件：补全词表 / 投影等不进入模型循环的动作，单独落一份。"""
from __future__ import annotations

import json
import time
from pathlib import Path


def _path(root: Path) -> Path:
    return Path(root) / ".harness" / "events" / "plugin.jsonl"


def record(root: Path, plugin: str, message: str, task_id: str = "",
           **data) -> None:
    path = _path(root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"ts": time.time(), "plugin": str(plugin), "task_id": str(task_id),
                 "message": str(message)[:200], "data": data}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def recent(root: Path, limit: int = 50) -> list[dict]:
    path = _path(root)
    if not path.is_file():
        return []
    result = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if limit > 0:
            lines = lines[-limit:]
        for line in lines:
            try:
                result.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        return []
    return result
