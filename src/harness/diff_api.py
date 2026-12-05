"""Diff 审阅接口：基线 vs 当前工作区。"""
from __future__ import annotations

from . import artifacts, versions


def _workspace(server, task_id: str):
    task = server.store.get(str(task_id))
    return task, artifacts.workspace_for(server.root, server.config,
                                         task, server.store)


def show(server, task_id: str) -> dict:
    task, ws = _workspace(server, task_id)
    return {"task_id": task.id, "files": versions.diff_task(server.root, task.id, ws)}


def reject(server, task_id: str) -> dict:
    task, ws = _workspace(server, task_id)
    restored = versions.rollback_baseline(server.root, task.id, ws)
    return {"ok": True, "restored": restored}
