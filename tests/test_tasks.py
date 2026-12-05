"""任务状态机测试：删不得、改不得、依赖要等。"""
import json

import pytest

from src.harness.tasks import Task, TaskError, TaskStore


def make_store(tmp_path, tasks=None):
    store = TaskStore(tmp_path / "tasks.json")
    for task in tasks or []:
        store.add(task)
    return store


def acceptance():
    return {"commands": ["python -m pytest tests/ -q"], "assert_points": ["断言点"]}


def test_delete_is_forbidden(tmp_path):
    """禁止删除 —— 防 Agent 把难题"改没"。"""
    store = make_store(tmp_path, [Task("T-001", "任务一", acceptance=acceptance())])
    with pytest.raises(TaskError, match="禁止删除"):
        store.delete("T-001")


def test_group_limit_note_is_still_resumable():
    """旧快照里 group_limit 被强制收尾后没留下 last_abort，note 仍能认出它。"""
    task = Task("T-1", "卡住", status="blocked",
                note="达到单轮 12 组动作上限，已强制收尾，交由验收判断。")
    assert task.can_resume is True
    budget = Task("T-2", "卡住", status="blocked",
                  note="触发硬止损: budget_exceeded。下一步: ...")
    assert budget.can_resume is True


def test_repair_orphans_creates_placeholder_root(tmp_path):
    store = make_store(tmp_path, [
        Task("T-1-1", "孤儿子任务", parent="T-1"),
    ])
    assert store.repair_orphans() == 1
    placeholder = store.get("T-1")
    assert placeholder.status == "blocked"
    assert "自动恢复" in placeholder.title


def test_recover_in_progress_returns_to_pending(tmp_path):
    """UI 进程中断留下的 in_progress 必须能退回 pending，否则续跑没入口。"""
    store = make_store(tmp_path, [Task("T-1", "卡住", acceptance=acceptance())])
    store.change_status("T-1", "in_progress")
    assert store.recover_in_progress() == 1
    assert store.get("T-1").status == "pending"


def test_archive_removes_subtree_and_keeps_history(tmp_path):
    store = make_store(tmp_path, [
        Task("T-1", "父任务"),
        Task("T-1-1", "子任务", parent="T-1"),
        Task("T-2", "孙任务", parent="T-1-1"),
    ])
    assert store.archive(["T-1"]) == 3
    assert store.tasks == []
    archived = json.loads((tmp_path / "tasks_archive.json").read_text(encoding="utf-8"))
    assert {item["id"] for item in archived} == {"T-1", "T-1-1", "T-2"}


def test_start_requires_acceptance(tmp_path):
    """没有验收标准的任务不允许开工。"""
    store = make_store(tmp_path, [Task("T-001", "没写验收标准的任务")])
    with pytest.raises(TaskError, match="acceptance"):
        store.change_status("T-001", "in_progress")


def test_illegal_transition(tmp_path):
    """pending 不能直接跳到 done。"""
    store = make_store(tmp_path, [Task("T-001", "任务一", acceptance=acceptance())])
    with pytest.raises(TaskError, match="不允许的状态迁移"):
        store.change_status("T-001", "done")


def test_superseded_needs_human(tmp_path):
    """作废任务必须人工确认，Agent 不得自行作废。"""
    store = make_store(tmp_path, [Task("T-001", "任务一", acceptance=acceptance())])
    with pytest.raises(TaskError, match="人工确认"):
        store.change_status("T-001", "superseded")


def test_revise_creates_new_task(tmp_path):
    """修订产生新任务并保留旧任务可追溯。"""
    store = make_store(tmp_path, [Task("T-001", "旧标题", acceptance=acceptance())])
    new = store.revise("T-001", "新标题", acceptance(), human_confirmed=True)
    assert new.id == "T-001-r2"
    assert store.get("T-001").status == "superseded"
    assert store.get("T-001").title == "旧标题"  # 原描述保持不变


def test_done_cannot_be_superseded(tmp_path):
    """回归：done 是终态，验收通过的任务不能再被作废。

    否则"已完成"这个结论可以被事后抹掉，等于给 Agent 留了反悔的口子。
    """
    store = make_store(tmp_path, [Task("T-001", "已验收", status="done",
                                       acceptance=acceptance())])
    with pytest.raises(TaskError, match="不允许的状态迁移"):
        store.change_status("T-001", "superseded", human_confirmed=True)
    assert store.get("T-001").status == "done"


def test_done_is_terminal_for_every_target(tmp_path):
    """回归：done 不能迁往任何状态，不只是 superseded。"""
    store = make_store(tmp_path, [Task("T-001", "已验收", status="done",
                                       acceptance=acceptance())])
    for target in ("pending", "in_progress", "blocked", "superseded"):
        with pytest.raises(TaskError, match="不允许的状态迁移"):
            store.change_status("T-001", target, human_confirmed=True)


def test_revise_rejects_done_task_with_clear_hint(tmp_path):
    """回归：revise 依赖 superseded，done 之后必须给出明确指引而不是内部报错。"""
    store = make_store(tmp_path, [Task("T-001", "已验收", status="done",
                                       acceptance=acceptance())])
    with pytest.raises(TaskError, match="终态"):
        store.revise("T-001", "想改标题", acceptance(), human_confirmed=True)
    assert len(store.tasks) == 1  # 不应半途建出新任务


def test_next_pending_respects_dependency(tmp_path):
    """依赖未完成的任务不该被取出来开工。"""
    tasks = [Task("T-001", "前置", acceptance=acceptance()),
             Task("T-002", "后续", depends_on=["T-001"], acceptance=acceptance())]
    store = make_store(tmp_path, tasks)
    assert store.next_pending().id == "T-001"
    store.change_status("T-001", "in_progress")
    store.change_status("T-001", "done")
    assert store.next_pending().id == "T-002"


def test_persistence(tmp_path):
    """状态改动要落盘，换一个实例读回来仍在。"""
    store = make_store(tmp_path, [Task("T-001", "任务一", acceptance=acceptance())])
    store.change_status("T-001", "in_progress")
    reloaded = TaskStore(tmp_path / "tasks.json")
    assert reloaded.get("T-001").status == "in_progress"


# ==================== 续跑 ====================

def test_can_resume_only_for_limit_stops(tmp_path):
    """因撞上限而停的才可续；验收失败的不给续。

    验收失败说明实现不对，再给额度只是重复烧同样的钱 —— 这是区分的意义。
    """
    stop_budget = Task("T-1", "x", status="blocked", last_abort="budget_exceeded",
                       acceptance=acceptance())
    stop_steps = Task("T-2", "x", status="blocked", last_abort="step_limit",
                      acceptance=acceptance())
    verify_fail = Task("T-3", "x", status="blocked", last_abort="",
                       acceptance=acceptance())
    running = Task("T-4", "x", status="in_progress", last_abort="budget_exceeded",
                   acceptance=acceptance())
    done = Task("T-5", "x", status="done", last_abort="", acceptance=acceptance())

    assert stop_budget.can_resume is True
    assert stop_steps.can_resume is True
    assert verify_fail.can_resume is False
    assert running.can_resume is False
    assert done.can_resume is False


def test_resumable_lists_only_eligible(tmp_path):
    store = make_store(tmp_path, [
        Task("T-1", "撞预算", status="blocked", last_abort="budget_exceeded",
             acceptance=acceptance()),
        Task("T-2", "验收失败", status="blocked", last_abort="", acceptance=acceptance()),
    ])
    got = store.resumable()
    assert [t.id for t in got] == ["T-1"]


def test_spent_tokens_and_resume_count_persist(tmp_path):
    """累计消耗与续跑次数要落盘 —— 用户据此判断还值不值得继续。"""
    store = make_store(tmp_path, [Task("T-1", "x", acceptance=acceptance())])
    task = store.get("T-1")
    task.spent_tokens = 36464
    task.resume_count = 1
    store.save()

    reloaded = TaskStore(tmp_path / "tasks.json")
    assert reloaded.get("T-1").spent_tokens == 36464
    assert reloaded.get("T-1").resume_count == 1
