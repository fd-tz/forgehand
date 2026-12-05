"""变更流：一份事件喂四个视图（diff / 时间线 / 素材 / 状态）。

从 webui.py 拆出来：这里只做"读事件 + 扫素材 + 拼 payload"，
不持有服务器状态，也不需要知道 HTTP。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core import holes, memory


def assets(project: Path, limit: int = 200) -> list[dict[str, Any]]:
    base = Path(project) / "assets"
    if not base.is_dir():
        return []
    items: list[dict[str, Any]] = []
    try:
        for path in sorted(base.rglob("*"))[:limit]:
            if path.is_file():
                items.append({
                    "path": path.relative_to(project).as_posix(),
                    "size": path.stat().st_size,
                    "suffix": path.suffix.lower(),
                })
    except OSError:
        return []
    return items


def stream(root: Path, project: Path, task_id: str,
           after_seq: int = 0) -> dict[str, Any]:
    items = memory.read_events(root, task_id, after_seq) if task_id else []
    return {"task_id": task_id, "events": items,
            "assets": assets(project),
            "rounds": list(reversed(memory.rounds(root)[-8:])),
            "views": memory.describe(root)}


def record_project_select(root: Path, target: Path) -> None:
    """选根是"人点的那一下"：允许，但留审计事件（hole=PROJECT_ROOT_SELECT）。"""
    try:
        memory.append_event(Path(root), "__project__", {
            "kind": "project_select",
            "tool": "project_root",
            "file": str(target),
            "hole": holes.PROJECT_ROOT_SELECT,
            "delta_add": 0, "delta_del": 0, "dup": False,
            "effective": False, "failed": False, "chars": 0,
            "intent": "用户切换项目根",
        })
    except OSError:
        pass


def logs(root: Path, after: float = 0.0) -> list[dict]:
    """最近一个日志文件的尾部事件，并把 tool_call 折成段序列。"""
    import json

    from ..core import instrument

    folder = Path(root) / ".agent_logs"
    files = sorted(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    if not files:
        return []
    events = []
    for line in files[-1].read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if float(data.get("ts", 0)) > after:
            events.append(data)
    events = events[-200:]
    tool_events = [item for item in events if item.get("stage") == "tool_call"]
    if tool_events:
        events.insert(0, {
            "ts": tool_events[-1].get("ts", 0), "level": "INFO",
            "stage": "segments", "task_id": tool_events[-1].get("task_id", ""),
            "message": instrument.collapse_segments(
                [item.get("data") or {} for item in tool_events]),
            "data": {},
        })
    return events


def state(server) -> dict:
    """工作台状态（从 webui 拆出：只读 store + 拼 payload）。"""
    import json

    from ..core import memory
    from . import editor_api, metrics
    from .tasks import TaskStore

    server.store = TaskStore(server.root / ".harness" / "tasks.json")
    server.store.repair_orphans()
    cost = {}
    try:
        cost = json.loads((server.root / ".agent_logs" / "cost_last.json")
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {
        "project": str(server.project),
        "running": server.running,
        "cost_task": server.current_task_id,
        "memory": memory.describe(server.root),
        "autonomy": metrics.summary(server.store.tasks),
        "desktop_notifications": server.desktop_notify,
        "key_configured": server.key_configured,
        "completion": editor_api.completion_enabled(server.config),
        "welcome_seen": bool((server.config.get("ui") or {}).get("welcome_seen", False)),
        "last_result": server.last_result,
        "tasks": [{"id": x.id, "title": x.title, "status": x.status,
                   "assignee": x.assignee, "parent": x.parent,
                   "human_hint": x.human_hint, "note": x.note,
                   "hint_count": int(getattr(x, "hint_count", 0) or 0),
                   "last_abort": x.last_abort, "last_error": x.last_error,
                   "can_resume": x.can_resume}
                  for x in server.store.tasks],
        "cost": cost,
    }
