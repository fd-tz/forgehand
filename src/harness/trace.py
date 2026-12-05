"""执行轨迹：把每一步的说明/工具/参数/输出落成可展开的卡片。"""
from __future__ import annotations

import json
import time
from pathlib import Path


def _path(root: Path, task_id: str) -> Path:
    safe = "".join(c for c in str(task_id or "unknown") if c.isalnum() or c in "-_")
    return Path(root) / ".harness" / "trace" / f"{safe or 'unknown'}.jsonl"


def record(root: Path, task_id: str, item: dict) -> None:
    item = dict(item)
    item.setdefault("ts", time.time())
    path = _path(root, task_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(item, ensure_ascii=False) + "\n")


_LOAD_CACHE: dict[str, tuple[int, int, list[dict]]] = {}


def load(root: Path, task_id: str, limit: int = 200) -> list[dict]:
    path = _path(root, task_id)
    if not path.is_file():
        return []
    try:
        st = path.stat()
        key = str(path.resolve())
        hit = _LOAD_CACHE.get(key)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size and len(hit[2]) >= min(limit, 200):
            return list(hit[2][-limit:])
    except OSError:
        pass
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    _LOAD_CACHE[str(path.resolve())] = (st.st_mtime_ns, st.st_size, list(rows))
    return rows


def clear(root: Path, task_id: str) -> None:
    try:
        _path(root, task_id).unlink()
    except OSError:
        pass
