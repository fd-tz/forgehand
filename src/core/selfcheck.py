"""自检报告：一次性把"为什么打不开"需要的信息收齐。

为什么单独做：用户机器上双击没反应时，控制台是隐藏的、日志也不一定看得到。
把路径、Python、窗口后端、端口、桥接状态写成一个 diagnose.txt，
放到 exe 旁边，用户直接发过来就能定位 —— 比来回猜十轮快。
"""
from __future__ import annotations

import json
import os
import socket
import sys
import traceback
from pathlib import Path
from typing import Any


def _port_free(port: int, host: str = "127.0.0.1") -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def collect(root: Path | None = None) -> dict[str, Any]:
    """收集运行环境事实（不跑模型、不写盘）。"""
    from . import desktop, runtime

    data: dict[str, Any] = {
        "frozen": runtime.is_frozen(),
        "app_root": str(runtime.app_root()),
        "bundle_root": str(runtime.bundle_root()),
        "app_root_ascii": runtime.app_root().as_posix().isascii(),
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "accept_python": runtime.python_executable() or "（未找到）",
        "temp": os.environ.get("TEMP", ""),
        "localappdata": os.environ.get("LOCALAPPDATA", ""),
        "ports": {str(port): _port_free(port) for port in (8787, 8788, 8789)},
        "bridge": runtime.bridge_status(),
        "data_root": str(root or runtime.app_root()),
    }
    try:
        data["window"] = desktop.describe("auto")
    except Exception as exc:
        data["window"] = f"探测失败: {exc}"
    try:
        import webview  # noqa: F401

        data["pywebview"] = True
    except Exception as exc:
        data["pywebview"] = f"{type(exc).__name__}: {exc}"
    try:
        from ..harness.loop import RalphLoop  # noqa: F401

        data["imports"] = "ok"
    except Exception:
        data["imports"] = traceback.format_exc(limit=3)
    try:
        from . import config as cfgmod

        cfgmod.load_config()
        data["config"] = str(cfgmod.CONFIG_PATH)
    except Exception as exc:
        data["config"] = f"读取失败: {exc}"
    return data


def render(data: dict[str, Any] | None = None) -> str:
    """渲染成人能读、也能直接发回来的文本。"""
    data = data or collect()
    lines = ["锻匠 / Forgehand · 环境自检", "=" * 36]
    for key, value in data.items():
        if isinstance(value, dict):
            lines.append(f"{key}:")
            for sub, item in value.items():
                lines.append(f"  {sub}: {item}")
        else:
            lines.append(f"{key}: {value}")
    lines.append("")
    lines.append("把这份文件发给作者即可定位启动问题。")
    return "\n".join(lines)


def write(path: Path | None = None, data: dict[str, Any] | None = None) -> Path:
    """写到 exe / 项目根旁边；返回文件路径。写失败也不抛（诊断本身不能崩）。"""
    from . import runtime

    target = Path(path) if path else runtime.app_root() / "diagnose.txt"
    try:
        target.write_text(render(data), encoding="utf-8")
    except OSError:
        target = Path(os.environ.get("TEMP", ".")) / "forgehand-diagnose.txt"
        try:
            target.write_text(render(data), encoding="utf-8")
        except OSError:
            pass
    return target


def as_json(data: dict[str, Any] | None = None) -> str:
    return json.dumps(data or collect(), ensure_ascii=False, indent=2)
