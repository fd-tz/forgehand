"""运行上限：让用户自己定工具调用步数与 token 预算，并解释这些数字。

为什么单独成模块：
- 这些值既影响 `BudgetGuard`（token/轮次/费用），也影响 loop 的
  `max_tool_steps`（单轮工具步数），改一处必须两边同时生效；
- 必须在写 config.json 前做范围校验，避免用户填 0 或 10 亿把程序锁死/烧钱。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..core import config as cfgmod

# key → (中文名, 下限, 上限, 说明)
LIMITS: dict[str, tuple[str, int, int, str]] = {
    "max_tool_steps": (
        "单轮工具步数", 1, 200,
        "一轮里最多调用多少次工具。读文件、写文件、跑测试、搜索，各算 1 次。"
        "用完会以 step_limit 停下、等下一轮；调太小会频繁停，调太大单轮更贵。"),
    "per_task_tokens": (
        "单任务 token", 1_000, 20_000_000,
        "一个任务最多消耗多少 token（输入 + 输出）。token 是模型的计费/长度单位："
        "1 个汉字约 1 token，1 个英文单词约 1~2 token；读进来的文件和历史都算输入。"),
    "per_call_tokens": (
        "单次输出 token", 256, 128_000,
        "模型一次回复最多输出多少 token。太小会在长代码写完前被截断。"),
    "max_rounds": (
        "任务轮次", 1, 200,
        "一个任务最多跑几轮。每轮 = 一组工具调用 + 一次验收。"),
    "max_session_tokens": (
        "会话 token", 0, 100_000_000,
        "本次打开程序累计最多用多少 token，跨任务累计；0 表示不限。"),
    "max_cost_yuan": (
        "费用上限（元）", 0, 100_000,
        "按 config 里的输入/输出单价估算的花费上限；0 表示不限。"),
    "max_billed_calls": (
        "按次计费工具", 0, 100_000,
        "联网搜索/抓取这类按次收费的工具，最多调用多少次；0 表示不限。"),
}

DEFAULTS = {key: cfgmod.DEFAULT_CONFIG["budget"].get(key, spec[1])
            for key, spec in LIMITS.items()}


def current(config: dict[str, Any]) -> dict[str, int]:
    budget = config.get("budget") or {}
    values = {}
    for key, spec in LIMITS.items():
        try:
            values[key] = int(budget.get(key, DEFAULTS[key]))
        except (TypeError, ValueError):
            values[key] = DEFAULTS[key]
    return values


def describe() -> list[dict[str, Any]]:
    """给页面用的字段说明（名称/范围/含义）。"""
    return [{"key": key, "label": spec[0], "min": spec[1], "max": spec[2],
             "help": spec[3], "default": DEFAULTS[key]}
            for key, spec in LIMITS.items()]


def validate(values: dict[str, Any]) -> dict[str, int]:
    """只接受登记过的键；越界夹到范围内，非数字报错。"""
    cleaned: dict[str, int] = {}
    for key, spec in LIMITS.items():
        if key not in values:
            continue
        try:
            number = int(float(values[key]))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{spec[0]} 必须是整数") from exc
        cleaned[key] = max(spec[1], min(spec[2], number))
    if not cleaned:
        raise ValueError("没有要保存的上限")
    return cleaned


def save(config: dict[str, Any], values: dict[str, Any],
         path: Path | None = None) -> dict[str, int]:
    """写进 config.json 的 budget 段，并同步内存里的 config。"""
    cleaned = validate(values)
    target = Path(path) if path else cfgmod.CONFIG_PATH
    if not target.is_file():
        cfgmod.init_config()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    budget = raw.setdefault("budget", {})
    budget.update(cleaned)
    target.write_text(json.dumps(raw, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    merged = config.setdefault("budget", {})
    merged.update(cleaned)
    return cleaned
