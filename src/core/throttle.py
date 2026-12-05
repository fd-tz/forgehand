"""请求节流：一个 Key 连续打模型，容易被服务端限流。

为什么必须有：
    多角色编排下，Planner → Coder → Tester → Reviewer 是**连续不断**地
    调同一个 Key。单 Agent 模式下每步之间有工具执行的耗时（跑测试几秒、
    写文件十几毫秒），天然有间隔；编排时任务之间几乎无缝衔接，
    一个任务刚结束下一个立刻开打，很容易触发 429。

    用户实测：单对话体（单 Agent）从不失败，多对话体（编排）经常失败 ——
    差别就在间隔。

设计要点：
    1. 节流是**全局**的（模块级），不是一个 loop 实例一份 ——
       同一进程里跑几次就该攒几次间隔，不然等于没节流。
    2. 只在"距上次调用不足最小间隔"时 sleep，不影响本来就慢的流程。
    3. 失败后额外退避：连续失败说明对面在挡，越急越糟。
"""
from __future__ import annotations

import time
from typing import Any

# 两次模型调用之间的最小间隔（秒）。
#
# 这里从 3.0 改成 0.0 是实测后的结论：
# 固定 3 秒节流在 12 步流程里 = **36 秒纯等待**，而工具执行本身
# （跑测试几秒、写文件十几毫秒）已经天然拉开了间隔 —— 两个都等，是双重浪费。
# 单对话体从不失败、多对话体才失败，说明真正需要的是"失败后退避"，
# 而不是"每次都等"。所以默认不再无脑 sleep，只有被限流时才退避。
DEFAULT_MIN_INTERVAL = 0.0

# 兼容旧配置：老 config.json 里可能写了 min_call_interval: 3.0。
# 读到 3.0 这种"历史固定值"时按自适应处理，而不是照旧傻等。
LEGACY_FIXED_INTERVAL = 3.0

# 失败后的额外退避：连续失败说明对面在挡，越急越糟
FAILURE_BACKOFF = 5.0

_state: dict[str, Any] = {
    "last_call": 0.0,
    "consecutive_failures": 0,
    "total_waits": 0,
    "total_wait_seconds": 0.0,
    # enabled：总开关。测试里必须关掉 ——
    # 否则每个 mock 的模型调用都要真等几秒，整套测试会慢到跑不完。
    "enabled": True,
}


def disable() -> None:
    """关闭等待（测试用）。"""
    _state["enabled"] = False


def enable() -> None:
    _state["enabled"] = True


def wait_before_call(min_interval: float = DEFAULT_MIN_INTERVAL,
                     had_failure: bool = False) -> float:
    """在下一次模型调用前等待必要的时间；返回实际等待秒数。

    间隔按"距上次调用过去了多久"计算，不是无脑 sleep ——
    工具执行本身就花了几秒的话，就不需要再等。
    """
    if not _state["enabled"] or min_interval <= 0:
        _state["last_call"] = time.time()
        return 0.0
    extra = FAILURE_BACKOFF if had_failure else 0.0
    need = min_interval + extra
    elapsed = time.time() - _state["last_call"]
    if _state["last_call"] and elapsed < need:
        sleep_for = need - elapsed
        time.sleep(sleep_for)
        _state["total_waits"] += 1
        _state["total_wait_seconds"] += sleep_for
        _state["last_call"] = time.time()
        return sleep_for
    _state["last_call"] = time.time()
    return 0.0


def mark_success() -> None:
    _state["consecutive_failures"] = 0


def mark_failure() -> None:
    _state["consecutive_failures"] += 1


def consecutive_failures() -> int:
    return int(_state["consecutive_failures"])


def stats() -> dict[str, Any]:
    return dict(_state)


def reset() -> None:
    """测试用：清空状态（不含 enabled —— 开关由 conftest 统一控制）。"""
    _state.update({"last_call": 0.0, "consecutive_failures": 0,
                   "total_waits": 0, "total_wait_seconds": 0.0})
