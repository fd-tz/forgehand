"""插件市场 HTTP 接口：只读安装，不执行插件代码。"""
from __future__ import annotations

import base64

from . import plugin_manager


def handle_get(server, path: str, query: dict) -> tuple[dict, bytes, str] | dict:
    if path == "/api/plugin-market":
        return {"ok": True, "plugins": plugin_manager.listing(server.root)}
    if path == "/api/plugin-icon":
        found = plugin_manager.icon(server.root, query.get("id", [""])[0])
        if not found:
            return {"ok": False, "error": "没有图标"}
        return {"ok": True, "icon": base64.b64encode(found[0]).decode()}
    return {"ok": False, "error": "未知插件接口"}


def handle_post(server, path: str, data: dict) -> dict:
    if path == "/api/plugin-inspect":
        return {"ok": True, **plugin_manager.inspect(server.root, data.get("path", ""))}
    if path == "/api/plugin-install":
        return {"ok": True, **plugin_manager.install(server.root, data.get("token", ""))}
    if path == "/api/plugin-remove":
        return {"ok": True, "removed": plugin_manager.remove(server.root, data.get("id", ""))}
    if path == "/api/plugin-discard":
        plugin_manager.discard(server.root, data.get("token", ""))
        return {"ok": True}
    return {"ok": False, "error": "未知插件接口"}
