"""VS Code 式快速打开 / 全局搜索 / 大纲。"""
from __future__ import annotations

from . import quick_open
from ..core import code_search


def handle(server, path: str, query: dict) -> dict:
    q = query.get("q", [""])[0]
    if path == "/api/quick-open":
        return {"items": quick_open.quick_open(server.project, q)}
    if path == "/api/outline":
        return {"items": quick_open.outline(server.project, query.get("path", [""])[0])}
    return {"items": code_search.search(server.project, q,
                                        glob=query.get("glob", [""])[0],
                                        max_results=50)}
