"""自主完成：验收兜底、止损后自动收尾、一轮自动修复。"""
import json

from src.core import config as cfgmod
from src.core.guard import BudgetExceeded
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_abort_auto_finishes_when_work_was_written_and_verify_passes(tmp_path):
    loop = build_loop(tmp_path)
    task = Task("T-1", "x", acceptance={"commands": ["python -m pytest -q"]})
    loop.tasks.add(task)
    loop.tasks.change_status("T-1", "in_progress")

    def round_with_write(task_arg, ctx):
        from src.core.rhythm import RoundRhythm

        loop._round_rhythm = RoundRhythm()
        loop._round_rhythm.effective_writes = 2
        loop._round_writes = []
        loop._round_writes.append("src/a.py")
        raise BudgetExceeded(loop.guard.abort("budget_exceeded", "钱用完了"))

    loop._run_one_round = round_with_write
    loop._verify = lambda *a, **k: (True, "ok")
    result = loop._execute_task(task)
    assert result.ok is True
    assert result.aborted is None
    assert task.status == "done"
    assert "自动收尾" in result.summary


def test_abort_without_writes_still_blocks(tmp_path):
    """没有任何有效写入时不能因为验收碰巧过了就标完成。"""
    loop = build_loop(tmp_path)
    task = Task("T-2", "x", acceptance={"commands": ["python -m pytest -q"]})
    loop.tasks.add(task)
    loop.tasks.change_status("T-2", "in_progress")

    def round_no_write(task_arg, ctx):
        raise BudgetExceeded(loop.guard.abort("step_limit", "步数用尽"))

    loop._run_one_round = round_no_write
    loop._verify = lambda *a, **k: (True, "ok")
    result = loop._execute_task(task)
    assert result.ok is False
    assert result.aborted["reason"] == "step_limit"
    assert task.status == "blocked"


def test_verify_failure_auto_repairs_once(tmp_path):
    loop = build_loop(tmp_path)
    task = Task("T-3", "x", acceptance={"commands": ["python -m pytest -q"]})
    loop.tasks.add(task)
    loop.tasks.change_status("T-3", "in_progress")
    calls = {"rounds": 0}

    def one_round(task_arg, ctx):
        calls["rounds"] += 1
        return "", False

    verdicts = iter([(False, "FAILED"), (True, "ok")])
    loop._run_one_round = one_round
    loop._verify = lambda *a, **k: next(verdicts)
    result = loop._execute_task(task)
    assert result.ok is True
    assert task.status == "done"
    assert calls["rounds"] == 2
    assert task.retry_count == 1


def test_verify_fallback_handles_wrong_test_path(tmp_path):
    loop = build_loop(tmp_path)
    (tmp_path / "src" / "tests").mkdir(parents=True, exist_ok=True)
    task = Task("T-4", "x", acceptance={"commands": ["pytest tests/ -q"]})

    def fake_command(command, ws):
        if command.startswith("pytest tests/"):
            return False, "$ pytest tests/\n[FAIL rc=4]\nERROR: file or directory not found: tests/"
        return True, f"$ {command}\n[OK rc=0]\n"

    loop._run_verify_command = fake_command
    ok, output = loop._verify(task, tmp_path)
    assert ok is True
    assert "[fallback]" in output


def test_example_config_autonomy_defaults():
    assert cfgmod.DEFAULT_CONFIG["rework"]["enabled"] is True
    assert cfgmod.DEFAULT_CONFIG["rework"]["auto_repairs"] == 1
