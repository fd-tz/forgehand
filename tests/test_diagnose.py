"""停止原因诊断：UI 要告诉用户为什么停、下一步怎么做。"""
from src.harness.diagnose import diagnose
from src.harness.tasks import Task


def test_verify_failed_says_rework_not_resume():
    task = Task("T-1", "写代码", status="blocked", note="验收失败",
                acceptance={"commands": ["python -m pytest -q"]})
    result = diagnose(task)
    assert result["reason"] == "verify_failed"
    assert result["can_resume"] is False
    assert "回炉重造" in result["action"]
    assert "不能只续跑" in result["action"]


def test_llm_error_says_fix_key_then_resume():
    task = Task("T-1", "写代码", status="blocked", last_abort="llm_error",
                acceptance={"commands": ["python -m pytest -q"]})
    result = diagnose(task)
    assert result["can_resume"] is True
    assert "Key" in result["suggestions"][0] or "网络" in result["suggestions"][0]
    assert "续跑" in result["action"]


def test_hard_stop_says_just_resume():
    task = Task("T-1", "写代码", status="blocked", last_abort="budget_exceeded",
                acceptance={"commands": ["python -m pytest -q"]})
    result = diagnose(task)
    assert result["can_resume"] is True
    assert "直接点续跑" in result["action"]


def test_group_limit_note_is_reported_as_resumable():
    task = Task("T-1", "写代码", status="blocked",
                note="达到单轮 12 组动作上限，已强制收尾，交由验收判断。")
    result = diagnose(task)
    assert result["reason"] == "group_limit"
    assert result["can_resume"] is True
    assert "直接点续跑" in result["action"]


def test_in_progress_says_recover_then_run():
    task = Task("T-1", "写代码", status="in_progress")
    result = diagnose(task)
    assert result["can_resume"] is True
    assert "退回 pending" in result["action"]


def test_done_has_no_resume():
    task = Task("T-1", "写代码", status="done")
    result = diagnose(task)
    assert result["can_resume"] is False
    assert "已完成" in result["action"]
