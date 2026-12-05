"""能力清单（capability manifest）：当前实际挂载了什么，可审计、可对比。

借 DSH `--dump-config` 的形状，但不引入插件运行时：这里只读配置与工具表，
输出稳定 JSON + revision；不执行任何插件代码。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..core import tools as core_tools
from . import dsh_compat, i18n

ROLES = ("Planner", "Coder", "Tester", "Reviewer", "single")
SCENARIOS = ("code", "writing", "research")


def _plugins(root: Path) -> list[str]:
    base = Path(root) / "src" / "ui" / "plugins"
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and (p / "index.json").is_file())


def build(root: Path, config: dict) -> dict:
    tools: dict[str, dict[str, list[str]]] = {}
    for scenario in SCENARIOS:
        tools[scenario] = {}
        for role in ROLES:
            try:
                rows = core_tools.tools_for_scenario(
                    scenario, role, web_enabled=bool((config.get("web") or {}).get("enabled", True)))
            except Exception:
                rows = []
            tools[scenario][role] = sorted(row["function"]["name"] for row in rows)
    model = dict(config.get("model") or {})
    compat = dsh_compat.scan(root)
    payload = {
        "product": "forgehand",
        "version": "2.4.0",
        "model": {"provider": model.get("provider", ""),
                  "base_url": model.get("base_url", ""),
                  "model": model.get("model", "")},
        "tools": tools,
        "limits": {"budget": dict(config.get("budget") or {}),
                   "sandbox": dict(config.get("sandbox") or {})},
        "features": {
            "languages": sorted(i18n.LOCALES) + sorted(i18n.load_plugin_locales(root)),
            "plugins": _plugins(root),
            "web_ui": True,
            "desktop_window": True,
            "tray": True,
        },
        "compat": {"dsh": compat},
        "mounted": {"core_loop": True, "web_ui": True, "plugins_read_only": True,
                    "plugin_runtime": False, "cordis": False,
                    "dsh_skills_read": True, "dsh_runtime": False},
    }
    payload["revision"] = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return payload
