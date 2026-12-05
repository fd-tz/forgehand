"""测试用的平台自适应命令构造器。

存在的理由：echo / sleep 在 Windows 上不存在，直接写会让测试在 Windows 全红。
用 python -c 模拟等价行为，让同一批测试在三平台都能真跑 ——
而不是用 skipif 把 Windows 上的沙箱测试全跳掉（那等于没测）。
"""
from __future__ import annotations

import sys

PYTHON = sys.executable or "python"


def echo_cmd(text: str = "hello") -> list[str]:
    """打印一行文本。等价于 Unix 的 echo。"""
    return [PYTHON, "-c", f"print({text!r})"]


def sleep_cmd(seconds: int = 5) -> list[str]:
    """睡眠指定秒数。等价于 Unix 的 sleep。"""
    return [PYTHON, "-c", f"import time; time.sleep({seconds})"]


def huge_output_cmd(chars: int = 50000) -> list[str]:
    """输出指定长度的文本，用于测输出截断。"""
    return [PYTHON, "-c", f"print('x' * {chars})"]


def exit_cmd(code: int = 1) -> list[str]:
    """以指定退出码结束，用于测返回码传递。"""
    return [PYTHON, "-c", f"import sys; sys.exit({code})"]
