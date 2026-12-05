"""桌面原生弹窗提醒（Windows MessageBox / Linux notify-send / macOS osascript）。

UI 页面里的弹窗只有浏览器打开时才看得到；任务跑到后台时，用户需要
系统级提醒。这里只做“提醒”，不参与任务状态机，失败也静默降级。
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading


def format_task_message(task_id: str, title: str, reason: str,
                        action: str, last_error: str = "") -> str:
    text = f"{task_id}  {title[:60]}\n\n原因：{reason}\n下一步：{action}"
    if last_error:
        text += f"\n\n最近错误：{last_error[:300]}"
    return text[:1200]


def format_confirm_message(task_id: str, title: str, reason: str,
                           action: str, last_error: str = "") -> str:
    return (format_task_message(task_id, title, reason, action, last_error)
            + "\n\n【确定】立即续跑\n【取消】结束，不再续跑")


def _windows_message(title: str, message: str, buttons: int) -> int:
    try:
        import ctypes
        # MB_ICONWARNING | MB_SYSTEMMODAL | MB_TOPMOST | MB_SETFOREGROUND
        return int(ctypes.windll.user32.MessageBoxW(
            None, message, title,
            buttons | 0x00000030 | 0x00001000 | 0x00040000 | 0x00010000))
    except Exception:
        return 0


def _windows(title: str, message: str) -> None:
    _windows_message(title, message, 0x00000000)   # MB_OK


def _windows_confirm(title: str, message: str) -> bool:
    return _windows_message(title, message, 0x00000001) == 1   # IDOK


def _linux(title: str, message: str) -> None:
    try:
        subprocess.Popen(["notify-send", title, message],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def _mac(title: str, message: str) -> None:
    try:
        subprocess.Popen(
            ["osascript", "-e",
             f'display notification {message!r} with title {title!r}'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def _linux_confirm(title: str, message: str) -> bool:
    try:
        proc = subprocess.run(["zenity", "--question", "--title", title,
                               "--text", message, "--ok-label", "确定",
                               "--cancel-label", "取消"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return proc.returncode == 0
    except Exception:
        return False


def _mac_confirm(title: str, message: str) -> bool:
    try:
        script = (f'display dialog {message!r} with title {title!r} '
                  'buttons {"取消", "确定"} default button "确定" cancel button "取消"')
        proc = subprocess.run(["osascript", "-e", script],
                              capture_output=True, text=True)
        return proc.returncode == 0 and "确定" in proc.stdout
    except Exception:
        return False


def confirm(title: str, message: str) -> bool:
    """同步询问；必须放到后台线程里调用，不能阻塞任务线程。"""
    if os.name == "nt":
        return _windows_confirm(title, message)
    if sys.platform == "darwin":
        return _mac_confirm(title, message)
    return _linux_confirm(title, message)


def confirm_task(task_id: str, title: str, reason: str,
                 action: str, on_ok, last_error: str = "") -> None:
    """桌面弹窗：确定立即续跑，取消结束。on_ok 在后台线程执行。"""
    message = format_confirm_message(task_id, title, reason, action, last_error)

    def worker() -> None:
        if confirm(f"Forgehand · 任务停止 {task_id}", message):
            try:
                on_ok()
            except Exception as exc:      # 续跑失败也要让用户看到
                notify("Forgehand · 续跑失败", f"{task_id}: {type(exc).__name__}: {exc}")

    threading.Thread(target=worker, daemon=True).start()


def notify(title: str, message: str) -> None:
    """异步弹窗；调用方（任务线程）绝不被 MessageBox 阻塞。"""
    if os.name == "nt":
        target = _windows
    elif sys.platform == "darwin":
        target = _mac
    else:
        target = _linux
    threading.Thread(target=target, args=(title, message), daemon=True).start()


def notify_task(task_id: str, title: str, reason: str,
                action: str, last_error: str = "") -> None:
    notify(f"Forgehand · 任务停止 {task_id}",
           format_task_message(task_id, title, reason, action, last_error))
