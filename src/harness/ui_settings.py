"""工作台设置：对话模型与界面语言（从 webui.py 外置以守住 800 行门禁）。"""
from __future__ import annotations

from typing import Any

from ..core import config as cfgmod
from . import i18n


def model_info(server) -> dict[str, Any]:
    model = dict(server.config.get("model") or {})
    return {"provider": model.get("provider", "deepseek"),
            "base_url": model.get("base_url", ""),
            "model": model.get("model", "")}


def save_model(server, data: dict[str, Any]) -> dict[str, Any]:
    base_url = str(data.get("base_url") or "").strip()
    model = str(data.get("model") or "").strip()
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("接口地址必须以 http:// 或 https:// 开头")
    if not model or len(model) > 200:
        raise ValueError("模型名不能为空且不超过 200 字符")
    current = dict(server.config.get("model") or {})
    current.update(provider=str(data.get("provider") or "custom"),
                   base_url=base_url, model=model)
    server.config["model"] = current
    cfgmod.save_config(server.config, server.root)
    return model_info(server)


def i18n_info(server) -> dict[str, Any]:
    ui = server.config.get("ui") or {}
    return i18n.catalog(server.root, str(ui.get("language") or ""))


def save_lang(server, code: str) -> dict[str, Any]:
    catalog = i18n_info(server)
    if code not in catalog["locales"]:
        raise ValueError(f"不支持的语言: {code}")
    ui = dict(server.config.get("ui") or {})
    ui["language"] = code
    server.config["ui"] = ui
    cfgmod.save_config(server.config, server.root)
    return i18n_info(server)
