"""终端输出：纯文本，不依赖任何颜色库，保证在 tmux / 日志重定向里都可读。"""
from __future__ import annotations

from typing import Any

WIDTH = 64


def rule(char: str = "─") -> str:
    """分隔线。"""
    return char * WIDTH


def title(text: str) -> None:
    """标题块。"""
    print(f"\n{rule('═')}\n{text}\n{rule('═')}")


def step(text: str) -> None:
    """步骤行。"""
    print(f"  ▸ {text}")


def ok(text: str) -> None:
    """成功行。"""
    print(f"  [OK] {text}")


def warn(text: str) -> None:
    """警告行。"""
    print(f"  [!]  {text}")


def fail(text: str) -> None:
    """失败行。"""
    print(f"  [X]  {text}")


def kv(key: str, value: Any) -> None:
    """键值行。"""
    print(f"  {key:<14}{value}")


def abort_report(payload: dict[str, Any]) -> None:
    """结构化止损报告（v2.1 · B3）：让用户知道为什么、做完了什么、下一步怎么办。"""
    title("任务止损")
    kv("原因", f"{payload.get('reason')}  {payload.get('detail', '')}")
    kv("已用轮次", payload.get("rounds_used"))
    kv("已用 token", f"{payload.get('tokens_used')}（输入 {payload.get('prompt_tokens', 0)} / 输出 {payload.get('completion_tokens', 0)}）")
    kv("已花", f"≈¥{payload.get('cost_yuan', 0)}")
    kv("按次调用", payload.get("billed_calls"))
    if payload.get("completed"):
        kv("已完成", ", ".join(payload["completed"]))
    if payload.get("pending"):
        kv("待办", ", ".join(payload["pending"]))
    if payload.get("last_error"):
        kv("最后错误", payload["last_error"])
    print("  建议下一步：")
    for item in payload.get("suggestions", []):
        print(f"    - {item}")
    if payload.get("can_continue"):
        warn("如要续跑，请先人工确认（合并与 push 永不自动执行）")
