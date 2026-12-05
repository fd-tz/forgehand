"""对已 blocked 的任务重跑外部验收；通过就收尾（DSH 式外部判据）。"""
from __future__ import annotations

from pathlib import Path


def recheck(server, task_id: str) -> dict:
    from ..core import config as cfgmod
    from .loop import RalphLoop

    try:
        key = cfgmod.get_api_key()
    except Exception:
        key = ""
    loop = RalphLoop(server.config, server.root, key)
    task = loop.tasks.get(str(task_id))
    workspace = loop.workspace_for(task)
    if not Path(workspace).is_dir():
        workspace = Path(server.project)
    # Coder 的验收在 Tester 那一步；重验时借用父任务的验收标准。
    if not (task.acceptance or {}).get("commands") and task.parent:
        try:
            parent_task = loop.tasks.get(task.parent)
            if (parent_task.acceptance or {}).get("commands"):
                task.acceptance = dict(parent_task.acceptance)
                loop.tasks.save()
        except Exception:
            pass
    passed, output = loop._verify(task, workspace)
    if not passed:
        return {"ok": False, "passed": False, "output": output[-3000:]}
    if task.status == "blocked":
        loop.tasks.change_status(task.id, "in_progress", note="重新验收通过，准备收尾")
    loop.tasks.change_status(task.id, "done", note="外部验收重新通过，自动收尾")
    parent = None
    if task.parent:
        parent = loop.tasks.get(task.parent)
        if parent.status == "blocked":
            loop.tasks.change_status(parent.id, "in_progress",
                                     note="子任务重新验收通过")
        loop._settle_parent(loop.tasks.get(parent.id))
    try:
        server.store.tasks = loop.tasks.tasks
        server.store.save()
    except Exception:
        pass
    return {"ok": True, "passed": True, "output": output[-3000:],
            "parent": getattr(parent, "status", "")}
