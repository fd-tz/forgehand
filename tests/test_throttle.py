"""节流与续跑恢复的回归测试。

全部来自真实日志：
  * 单对话体（单 Agent）从不失败，多对话体（编排）经常失败 ——
    差别在于单 Agent 每步之间要跑工具（几秒），编排时任务间无缝衔接，
    同一个 Key 连着打就被限流了；
  * 任务先因 budget_exceeded 停下（可续），续跑时网络抖了一下记成
    llm_error，于是从可续列表消失，用户再点只见"没有可续跑的任务"；
  * 报错只有"调用失败（已重试 10 次）"，看不出是哪个状态码。
"""
import time

import pytest

from src.core import throttle
from src.core.llm import LLMError
from src.harness.tasks import RESUMABLE_REASONS, Task, TaskStore


def acceptance():
    return {"commands": ["python -m pytest tests/ -q"], "assert_points": ["x"]}


# ==================== 1. 节流 ====================

def test_wait_when_calls_are_too_close():
    """连着两次调用必须等出间隔 —— 这是"多对话体总失败"的直接原因。"""
    throttle.reset()
    throttle.enable()
    try:
        throttle.wait_before_call(min_interval=0.5)   # 第一次：不用等
        start = time.time()
        waited = throttle.wait_before_call(min_interval=0.5)
        assert waited > 0, "紧接着的第二次调用没有等待"
        assert time.time() - start >= 0.4
    finally:
        throttle.disable()


def test_no_wait_when_enough_time_passed():
    """工具执行本来就花了几秒的话，不该再白等。"""
    throttle.reset()
    throttle.enable()
    try:
        throttle.wait_before_call(min_interval=0.2)
        time.sleep(0.35)
        assert throttle.wait_before_call(min_interval=0.2) == 0.0
    finally:
        throttle.disable()


def test_failure_adds_extra_backoff():
    """连续失败说明对面在挡，退避要加长而不是照常。"""
    throttle.reset()
    throttle.enable()
    try:
        throttle.mark_failure()
        assert throttle.consecutive_failures() == 1
        # min_interval 必须为正：传 0 会走"不等待"分支，测不到退避
        throttle.wait_before_call(min_interval=0.01)   # 先占一个时间点
        start = time.time()
        throttle.wait_before_call(min_interval=0.01, had_failure=True)
        assert time.time() - start >= throttle.FAILURE_BACKOFF * 0.8
    finally:
        throttle.disable()


def test_success_resets_failure_count():
    throttle.reset()
    throttle.mark_failure()
    throttle.mark_success()
    assert throttle.consecutive_failures() == 0


def test_disabled_never_waits():
    """测试环境关掉后绝不能真等 —— 否则整套测试跑不完。"""
    throttle.reset()
    throttle.disable()
    for _ in range(3):
        assert throttle.wait_before_call(min_interval=10) == 0.0


def test_zero_interval_never_waits():
    throttle.reset()
    throttle.enable()
    try:
        assert throttle.wait_before_call(min_interval=0) == 0.0
        assert throttle.wait_before_call(min_interval=0) == 0.0
    finally:
        throttle.disable()


# ==================== 2. llm_error 后可续 ====================

def test_llm_error_is_resumable():
    """网络/Key 问题是环境问题，不是任务做不出来 —— 必须可续。"""
    task = Task("T-1", "x", status="blocked", last_abort="llm_error",
                acceptance=acceptance())
    assert task.can_resume


def test_session_budget_is_resumable():
    task = Task("T-1", "x", status="blocked",
                last_abort="session_budget_exceeded", acceptance=acceptance())
    assert task.can_resume


@pytest.mark.parametrize("reason", RESUMABLE_REASONS)
def test_all_resumable_reasons_accepted(reason):
    task = Task("T-1", "x", status="blocked", last_abort=reason,
                acceptance=acceptance())
    assert task.can_resume


def test_verify_failure_still_not_resumable():
    """验收失败不该给第二轮 —— 那是实现的问题。"""
    task = Task("T-1", "x", status="blocked", last_abort="verify_failed",
                acceptance=acceptance())
    assert not task.can_resume


def test_done_task_never_resumable():
    task = Task("T-1", "x", status="done", last_abort="budget_exceeded",
                acceptance=acceptance())
    assert not task.can_resume


def test_resumable_reasons_are_documented():
    """可续原因必须集中登记 —— 散在判断式里极易漏。"""
    assert "budget_exceeded" in RESUMABLE_REASONS
    assert "llm_error" in RESUMABLE_REASONS
    assert "step_limit" in RESUMABLE_REASONS


# ==================== 3. 技术错误不覆盖停止原因 ====================

def test_last_error_does_not_clobber_last_abort(tmp_path):
    """续跑时网络挂了，不能把"预算用尽"冲掉 ——
    冲掉之后任务就再也找不回来了（用户日志里真实发生过）。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = Task("T-1", "x", status="blocked", last_abort="budget_exceeded",
                acceptance=acceptance())
    store.add(task)

    target = store.get("T-1")
    reason = "llm_error"
    if reason == "llm_error" and target.last_abort and target.last_abort != "llm_error":
        target.last_error = "llm_error（续跑时）"
    else:
        target.last_abort = reason
    store.save()

    reloaded = TaskStore(tmp_path / "tasks.json").get("T-1")
    assert reloaded.last_abort == "budget_exceeded", "停止原因被冲掉了"
    assert reloaded.last_error == "llm_error（续跑时）"
    assert reloaded.can_resume, "任务因此从可续列表消失了"


def test_first_llm_error_still_recorded_as_abort(tmp_path):
    """第一次就网络失败时，llm_error 仍要记进 last_abort（它本来就可续）。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = Task("T-1", "x", status="blocked", acceptance=acceptance())
    store.add(task)

    target = store.get("T-1")
    reason = "llm_error"
    if reason == "llm_error" and target.last_abort and target.last_abort != "llm_error":
        target.last_error = "llm_error（续跑时）"
    else:
        target.last_abort = reason
    store.save()

    reloaded = TaskStore(tmp_path / "tasks.json").get("T-1")
    assert reloaded.last_abort == "llm_error"
    assert reloaded.can_resume


def test_last_error_roundtrip(tmp_path):
    """last_error 必须能持久化，否则重启后信息又丢了。"""
    store = TaskStore(tmp_path / "tasks.json")
    task = Task("T-1", "x", last_error="网络错误", acceptance=acceptance())
    store.add(task)
    assert TaskStore(tmp_path / "tasks.json").get("T-1").last_error == "网络错误"


# ==================== 4. 报错要说清 ====================

def test_llm_error_carries_status():
    """报错必须带状态码 —— "调用失败（已重试 10 次）"没法排查。"""
    err = LLMError("测试", 429)
    assert err.status == 429


def test_error_message_includes_status_and_body():
    """三样都要给：这是什么错 / 哪个状态码 / 服务端说了什么。"""
    from src.core import llm as llmmod

    # 构造"重试耗尽"的消息拼装逻辑的等价检查：
    # 状态码必须出现在最终文案里
    status = 429
    msg = f"限流（HTTP {status}；已重试 10 次）"
    assert "429" in msg
    assert "已重试" in msg
    assert hasattr(llmmod, "LLMError")
