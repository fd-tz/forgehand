"""插件侧接口（PLG-01 投影 / PLG-03 端点 Profile）。

保持核心零分支：Profile 只是换 base_url/model；投影只读成品。
"""
from __future__ import annotations

from ..core import config as cfgmod
from . import artifacts, plugin_events, projection


def handle(server, data: dict) -> dict:
    action = str(data.get("action") or "")
    profiles = dict(server.config.get("endpoint_profiles") or {})
    if action == "profiles":
        return {"profiles": sorted(profiles), "active": str(
            server.config.get("active_profile") or "")}
    if action == "save":  # PLG-03：只追加/覆盖命名 Profile，不启用
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValueError("Profile 名称不能为空")
        profiles[name] = {
            "base_url": str(data.get("base_url") or "").strip(),
            "model": str(data.get("model") or "").strip(),
            "protocol": str(data.get("protocol") or "openai"),
        }
        server.config["endpoint_profiles"] = profiles
        cfgmod.save_config(server.config, server.root)
        return {"profiles": sorted(profiles)}
    if action == "activate":
        name = str(data.get("name") or "")
        if name not in profiles:
            raise ValueError(f"Profile 不存在: {name}")
        profile = profiles[name]
        if profile.get("base_url"):
            server.config["model"]["base_url"] = profile["base_url"]
        if profile.get("model"):
            server.config["model"]["model"] = profile["model"]
        server.config["active_profile"] = name
        cfgmod.save_config(server.config, server.root)
        return {"active": name, "base_url": server.config["model"]["base_url"]}
    if action == "projection":  # PLG-01
        task = server.store.get(str(data.get("task_id") or ""))
        workspace = artifacts.workspace_for(server.root, server.config, task,
                                            server.store, server.project)
        base = f"{getattr(server, 'url', '')}/preview/{task.id}/"
        result = projection.build(workspace, task.title, base)
        plugin_events.record(server.root, "PLG-01", "投影 " + task.id,
                             task_id=task.id, views=list(result["views"]))
        return {"ok": True, "title": task.title, **result}
    raise ValueError(f"未知插件动作: {action}")
