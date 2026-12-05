"""R7：Tester 失败后回炉 Coder，再由新的 Tester 复验。"""
import json

from src.core import config as cfgmod
from src.harness.loop import RalphLoop
from src.harness.results import RoundResult
from src.harness.tasks import Task


def build_loop(tmp_path, enabled=True) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    conf["export"]["enabled"] = False
    conf["rework"] = {"enabled": enabled, "max_attempts": 1}
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_tester_failure_reworks_once(tmp_path, monkeypatch):
    loop = build_loop(tmp_path)
    parent = Task("T-1", "父任务", status="in_progress", assignee="single")
    failed = Task("T-1-2", "Tester 失败", status="blocked", assignee="Tester",
                  acceptance={"commands": ["python -m pytest tests/ -q"]},
                  parent="T-1")
    loop.tasks.add(parent)
    loop.tasks.add(failed)

    seen = []

    def fake_execute(task, **kwargs):
        seen.append((task.id, task.assignee))
        loop.tasks.change_status(task.id, "in_progress")
        loop.tasks.change_status(task.id, "done", note="mock")
        return RoundResult(task.id, True, "ok", 1, 1)

    monkeypatch.setattr(loop, "_execute_task", fake_execute)
    assert loop._try_rework(failed, []) is True
    assert [role for _, role in seen] == ["Coder", "Tester"]
    assert loop.tasks.get("T-1-2").status == "superseded"
    assert loop.tasks.get("T-1").status == "done"


def test_rework_disabled_does_nothing(tmp_path):
    loop = build_loop(tmp_path, enabled=False)
    failed = Task("T-1-2", "Tester 失败", status="blocked", assignee="Tester",
                  acceptance={"commands": ["python -m pytest tests/ -q"]},
                  parent="T-1")
    assert loop._try_rework(failed, []) is False


def test_chain_retry_count_is_shared_between_parent_and_children(tmp_path):
    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-1", "父"))
    loop.tasks.add(Task("T-1-1", "子一", parent="T-1", retry_count=2))
    loop.tasks.add(Task("T-1-2", "子二", parent="T-1", retry_count=0))
    assert loop._chain_retry_count(loop.tasks.get("T-1-2")) == 2


def test_breaker_trips_after_three_retries(tmp_path, monkeypatch):
    """第 4 轮不再启动：标 failed_hard，并向 UI 报警（CHG-12）。"""
    loop = build_loop(tmp_path)
    loop.cfg["rework"] = {"enabled": True, "max_retries": 3}
    loop.tasks.add(Task("T-1", "父任务", status="in_progress"))
    failed = Task("T-1-2", "Tester 失败", status="blocked", assignee="Tester",
                  acceptance={"commands": ["python -m pytest tests/ -q"]},
                  parent="T-1", retry_count=3)
    loop.tasks.add(failed)

    started = []
    monkeypatch.setattr(loop, "_execute_task",
                        lambda task, **kw: started.append(task.id))
    assert loop._try_rework(failed, []) is False
    assert started == [], "熔断后不该再启动任何一轮"
    assert loop.tasks.get("T-1-2").status == "failed_hard"
    assert loop.tasks.get("T-1-2").last_abort == "failed_hard"


def test_failed_hard_is_terminal_and_not_resumable(tmp_path):
    from src.harness.tasks import TRANSITIONS, TaskStore

    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-1", "x", status="blocked"))
    task = loop.tasks.change_status("T-1", "failed_hard", note="熔断")
    assert task.status == "failed_hard"
    assert TRANSITIONS["failed_hard"] == set()
    assert TaskStore(loop.tasks.path).get("T-1").can_resume is False


def test_rework_title_prefix_is_not_stacked(tmp_path, monkeypatch):
    """「回炉: 回炉: 回炉:」不能再叠（CHG-12）。"""
    loop = build_loop(tmp_path)
    loop.cfg["rework"] = {"enabled": True, "max_retries": 3}
    loop.tasks.add(Task("T-1", "父任务", status="in_progress"))
    failed = Task("T-1-2", "回炉: 回炉: 做一款计算器", status="blocked",
                  assignee="Tester",
                  acceptance={"commands": ["python -m pytest tests/ -q"]},
                  parent="T-1")
    loop.tasks.add(failed)

    def fake_execute(task, **kwargs):
        loop.tasks.change_status(task.id, "in_progress")
        loop.tasks.change_status(task.id, "done", note="mock")
        return RoundResult(task.id, True, "ok", 1, 1)

    monkeypatch.setattr(loop, "_execute_task", fake_execute)
    assert loop._try_rework(failed, []) is True
    titles = [t.title for t in loop.tasks.tasks if t.id.startswith("T-1-RE")]
    assert titles and all(t.count("回炉") == 1 for t in titles)
