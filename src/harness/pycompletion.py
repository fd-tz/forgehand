"""Python 标准库补全：内置补全插件的数据与查询。

数据由构建时 `dir()` 生成到 `src/ui/plugins/python_stdlib/modules.json`，
运行时只读；不 import 用户代码，也不联网。
"""
from __future__ import annotations

import json
from pathlib import Path

from ..core import runtime

_NAME = "python_stdlib"


def base() -> Path:
    for candidate in (runtime.resource_path("src", "ui", "plugins", _NAME),
                      runtime.app_root() / "src" / "ui" / "plugins" / _NAME):
        if candidate.is_dir():
            return candidate
    return Path("src/ui/plugins") / _NAME


def _load() -> dict[str, list[str]]:
    try:
        data = json.loads((base() / "modules.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): [str(x) for x in v] for k, v in data.items()
            if isinstance(v, list)}


def modules() -> list[str]:
    return sorted(_load())


def attrs(module: str) -> list[str]:
    return _load().get(str(module or ""), [])[:400]


def guide() -> str:
    for path in (runtime.resource_path("src", "ui", "plugins", "PLUGIN_GUIDE.md"),
                 runtime.app_root() / "src" / "ui" / "plugins" / "PLUGIN_GUIDE.md"):
        try:
            if path.is_file():
                return path.read_text(encoding="utf-8")
        except OSError:
            continue
    return "插件说明缺失"
