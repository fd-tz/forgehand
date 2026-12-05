"""系统文件夹 / 文件选择框：给不会填路径的人一个「点一下」的入口。

为什么走 PowerShell：
- 主进程跑着 pywebview / 工作台服务，HTTP 线程里直接弹 Tk 会撞主线程；
- PowerShell 的 FolderBrowserDialog / OpenFileDialog 是系统原生控件，
  独立进程弹，选完把路径回传，不依赖浏览器能力。
- 只在用户点按钮时调用，取消返回空串；超时返回空串，不阻塞页面。
"""
from __future__ import annotations

import subprocess
import sys

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TIMEOUT = 180


def _quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _run(script: str) -> str:
    if sys.platform != "win32":
        return ""
    try:
        result = subprocess.run(
            ["powershell", "-STA", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=TIMEOUT,
            creationflags=CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return (result.stdout or "").strip()


def folder(initial: str = "") -> str:
    script = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
        "$d.Description='选择文件夹';$d.ShowNewFolderButton=$true;"
        + (f"$d.SelectedPath={_quote(initial)};" if initial else "")
        + "if($d.ShowDialog() -eq 'OK'){Write-Output $d.SelectedPath}")
    return _run(script)


def file(initial: str = "") -> str:
    script = (
        "Add-Type -AssemblyName System.Windows.Forms;"
        "$d=New-Object System.Windows.Forms.OpenFileDialog;"
        "$d.Title='选择文件';$d.Filter='所有文件 (*.*)|*.*';"
        + (f"$d.InitialDirectory={_quote(initial)};" if initial else "")
        + "if($d.ShowDialog() -eq 'OK'){Write-Output $d.FileName}")
    return _run(script)


def safe_initial(path: str) -> str:
    """弹框的起始目录：不合法就留空，避免 PowerShell 报错。"""
    from pathlib import Path

    text = str(path or "").strip()
    if not text:
        return ""
    try:
        candidate = Path(text)
        if candidate.is_dir():
            return str(candidate)
    except OSError:
        pass
    return ""
