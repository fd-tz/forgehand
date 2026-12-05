# tests/test_token_meter.py
import pytest
from src.core.token_meter import TokenMeter, BudgetExceededError


def test_reserve_within_limit():
    meter = TokenMeter(per_task_limit=100)
    meter.reserve("hello world", max_output_tokens=20)
    assert meter.used == meter.estimate_tokens("hello world") + 20
    assert meter.calls == 0


def test_reserve_exceeds_raises():
    meter = TokenMeter(per_task_limit=10)
    with pytest.raises(BudgetExceededError) as exc:
        meter.reserve("中文测试", max_output_tokens=10)

    err = exc.value
    assert err.reason == "per_task_limit_exceeded"
    assert err.limit == 10
    assert meter.used == 0


def test_commit_replaces_estimate():
    meter = TokenMeter(per_task_limit=100)
    meter.reserve("abcdefgh", max_output_tokens=10)  # est prompt = 2
    meter.commit(prompt_tokens=3, completion_tokens=5)

    assert meter.used == 8
    assert meter.prompt_tokens == 3
    assert meter.completion_tokens == 5
    assert meter.calls == 1


def test_commit_estimate_on_failure():
    meter = TokenMeter(per_task_limit=100)
    meter.reserve("中文", max_output_tokens=10)  # est prompt = 2
    meter.commit_estimate(max_output_tokens=10)

    assert meter.used == 12
    assert meter.prompt_tokens == 2
    assert meter.completion_tokens == 10
    assert meter.calls == 1


def test_reset_clears_state():
    meter = TokenMeter(per_task_limit=100)
    meter.reserve("test", max_output_tokens=5)
    meter.commit(prompt_tokens=1, completion_tokens=2)
    meter.reset()

    assert meter.used == 0
    assert meter.prompt_tokens == 0
    assert meter.completion_tokens == 0
    assert meter.calls == 0


def test_usage_ratio_and_remaining():
    meter = TokenMeter(per_task_limit=50)
    meter.reserve("abc", max_output_tokens=7)  # est prompt = 1
    assert meter.used == 8
    assert meter.remaining == 42
    assert meter.usage_ratio == 8 / 50
