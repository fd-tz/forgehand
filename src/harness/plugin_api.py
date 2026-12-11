"""插件市场 HTTP 接口：只读安装，不执行插件代码。"""
from __future__ import annotations

import base64

from . import plugin_manager, plugin_market, updater
from . import license as license_mod


def handle_get(server, path: str, query: dict) -> tuple[dict, bytes, str] | dict:
    if path == "/api/plugin-market":
        return {"ok": True, "plugins": plugin_manager.listing(server.root)}
    if path == "/api/plugin-autopilot":
        return {"ok": True, "running": bool(server.running),
                "task_id": server.current_task_id,
                "last_result": server.last_result,
                "report": dict(getattr(server, "autopilot_report", {}) or {})}
    if path == "/api/plugin-update-check":
        return {"ok": True, **updater.check(server.root, server.config,
                                            force=bool(query.get("refresh")))}
    if path == "/api/plugin-market-remote":
        return {"ok": True, **plugin_market.load(server.root, server.config,
                                                  force=bool(query.get("refresh")))}
    if path == "/api/plugin-icon":
        found = plugin_manager.icon(server.root, query.get("id", [""])[0])
        if not found:
            return {"ok": False, "error": "没有图标"}
        return {"ok": True, "icon": base64.b64encode(found[0]).decode()}
    return {"ok": False, "error": "未知插件接口"}


def handle_post(server, path: str, data: dict) -> dict:
    if path == "/api/plugin-autopilot":
        action = str(data.get("action", "start"))
        if action == "stop":
            server.control.set_stopped(True)
            return {"ok": True, "running": bool(server.running), "stopped": True}
        if action == "start":
            server.start_run("", "autopilot")
            return {"ok": True, "running": True}
        return {"ok": False, "error": "未知 autopilot 动作"}
    if path == "/api/plugin-inspect":
        return {"ok": True, **plugin_manager.inspect(server.root, data.get("path", ""))}
    if path == "/api/plugin-install":
        return {"ok": True, **plugin_manager.install(server.root, data.get("token", ""))}
    if path == "/api/plugin-remove":
        return {"ok": True, "removed": plugin_manager.remove(server.root, data.get("id", ""))}
    if path == "/api/plugin-discard":
        plugin_manager.discard(server.root, data.get("token", ""))
        return {"ok": True}
    if path == "/api/plugin-market-fetch":
        return {"ok": True, **plugin_market.fetch(server.root, server.config,
                                                   str(data.get("id", "")))}
    if path == "/api/plugin-market-refresh":
        return {"ok": True, **plugin_market.load(server.root, server.config, force=True)}
    if path == "/api/plugin-license-verify":
        try:
            return {"ok": True, "payload": license_mod.verify(
                str(data.get("token", "")), str(data.get("plugin", "")))}
        except license_mod.LicenseError as exc:
            return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": "未知插件接口"}
