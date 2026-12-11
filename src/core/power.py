"""Windows 防休眠：SetThreadExecutionState。非 Windows 为 no-op。"""
from __future__ import annotations

import contextlib
import sys

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


@contextlib.contextmanager
def keep_awake(display: bool = False):
    """挂机期间阻止系统睡眠；退出上下文时恢复默认策略。"""
    handle = None
    if sys.platform == "win32":
        try:
            import ctypes
            flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED
            if display:
                flags |= ES_DISPLAY_REQUIRED
            handle = ctypes.windll.kernel32.SetThreadExecutionState(flags)
        except Exception:  # noqa: BLE001 —— 防休眠失败不应阻止任务
            handle = None
    try:
        yield
    finally:
        if handle is not None:
            try:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
            except Exception:  # noqa: BLE001
                pass
