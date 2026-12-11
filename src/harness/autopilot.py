"""AutoPilot：顺序消费 pending 队列，跳过失败任务，按总时长/预算收尾。

安全边界：
- 不调用 /api/exec，不绕过 UI 确认；
- 每个任务仍走 RalphLoop 现有 sandbox/验收/预算；
- 只自动推进队列，遇到 blocked/failed_hard 记录后跳到下一个；
- 总时长通过停止标志 + 任务级 wall clock 双重约束。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from ..core.guard import BudgetExceeded


def _report_path(root: Path) -> Path:
    folder = Path(root) / ".harness"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / ("autopilot_report_" + time.strftime("%Y%m%d_%H%M%S") + ".json")


def run(server, loop, hours: float, max_tasks: int = 20,
        stop_event: threading.Event | None = None) -> dict:
    """在后台线程里推进队列；返回晨报，不抛任务异常。"""
    started = time.time()
    deadline = started + max(0.1, float(hours)) * 3600
    stop_event = stop_event or threading.Event()
    entries: list[dict] = []
    reason = "queue_empty"
    while len(entries) < max(0, int(max_tasks)) and time.time() < deadline:
        if stop_event.is_set() or server.control.read().stopped:
            reason = "stopped"
            break
        pending = loop.tasks.next_pending()
        if pending is None:
            reason = "queue_empty"
            break
        if pending.parent is None:
            try:
                loop.run_pipeline(pending.id)
            except BudgetExceeded as exc:
                entries.append({"id": pending.id, "status": "budget",
                                "reason": exc.payload.get("reason", "")})
                reason = "budget"
                break
            except Exception as exc:  # noqa: BLE001
                entries.append({"id": pending.id, "status": "error",
                                "reason": f"{type(exc).__name__}: {exc}"[:300]})
                reason = "task_error"
                continue
        else:
            try:
                loop.run_next()
            except BudgetExceeded as exc:
                entries.append({"id": pending.id, "status": "budget",
                                "reason": exc.payload.get("reason", "")})
                reason = "budget"
                break
            except Exception as exc:  # noqa: BLE001
                entries.append({"id": pending.id, "status": "error",
                                "reason": f"{type(exc).__name__}: {exc}"[:300]})
                reason = "task_error"
                continue
        task = loop.tasks.get(pending.id)
        entries.append({"id": task.id, "title": task.title,
                        "status": task.status,
                        "abort": task.last_abort or ""})
        if task.status in ("blocked", "failed_hard"):
            # failed_hard 是终态，不改状态；blocked 保留给人工看病历。
            continue
        if loop.guard.max_session_tokens and loop.guard.session_tokens >= loop.guard.max_session_tokens:
            reason = "session_budget"
            break
    report = {
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(started)),
        "ended_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "hours": hours,
        "max_tasks": max_tasks,
        "reason": reason,
        "tasks": entries,
        "done": sum(1 for x in entries if x.get("status") == "done"),
        "blocked": sum(1 for x in entries if x.get("status") in ("blocked", "failed_hard")),
        "tokens": getattr(getattr(loop, "guard", None), "session_tokens", 0),
        "cost_yuan": round(getattr(getattr(loop, "guard", None), "cost_yuan", 0.0), 4),
        "seconds": round(time.time() - started),
    }
    path = _report_path(server.root)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["report"] = str(path)
    return report
