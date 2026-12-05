"""插件子进程拉起：清洗环境变量、限定 CWD、注入一次性 Token。

状态：**预留、未接线**。

当前生产路径没有任何调用点；`capabilities` 里 `plugin_runtime=False`，
Web UI 的插件页也只做只读展示、安装/卸载和验签，不会执行插件代码。

这个文件目前只被 `tests/test_plugin_runner.py` 用来验证“如果未来要执行，
环境清洗和路径校验应该怎么做”。不要把它当成已交付的插件运行时；
在接线之前，`spawn_plugin()` 不应从业务代码调用。
"""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

KEEP_ENV = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "COMSPEC",
            "PATHEXT", "NUMBER_OF_PROCESSORS")
TOKEN_ENV = "FORGEHAND_PLUGIN_TOKEN"


def clean_env(plugin_data: Path, token: str) -> dict[str, str]:
    """只保留运行 Python 必需的系统变量；用户的 API Key 一律不继承。"""
    env = {key: os.environ[key] for key in KEEP_ENV if key in os.environ}
    env["PYTHONPATH"] = ""
    env["PYTHONIOENCODING"] = "utf-8"
    env["HOME"] = str(plugin_data)
    env["USERPROFILE"] = str(plugin_data)
    env[TOKEN_ENV] = token
    return env


def spawn_plugin(plugin_dir: Path, entry_point: str, data_dir: Path
                 ) -> tuple[subprocess.Popen, str]:
    """拉起插件入口；返回 (进程, token)。不把插件目录加入 PYTHONPATH。

    预留 API：当前生产代码不调用，只有测试覆盖。接线前需先补权限模型、
    超时/资源上限和产物审计，不能直接把此函数暴露给 Web UI。
    """
    plugin_dir = Path(plugin_dir).resolve()
    entry = (plugin_dir / entry_point).resolve()
    if plugin_dir not in entry.parents:
        raise ValueError("插件入口越界")
    if not entry.is_file() or entry.suffix.lower() != ".py":
        raise ValueError("第一版只允许 Python 入口")
    data_dir = Path(data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    proc = subprocess.Popen(
        [sys.executable, str(entry)],
        cwd=str(data_dir),
        env=clean_env(data_dir, token),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, encoding="utf-8",
        errors="replace",
    )
    return proc, token
