"""工作区隔离与"撞上限不能被标成通过"的回归测试。

这两个都是真实事故：
1. 所有任务共享同一个工作区 → 上一个任务的文件混进这一个，
   导出到桌面时把历史项目一起拷走（用户看到"10 个文件"里有一半不是这次的）。
2. 撞了单轮步数上限，但验收命令恰好通过 → 任务被标成 done，
   事后想续跑却找不到可续任务（can_resume 只对 blocked 生效）。
"""
import json


from src.core import config as cfgmod
from src.core.llm import ChatResult
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path):
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def acceptance():
    return {"commands": ["python -m pytest tests/ -q"], "assert_points": ["x"]}


# ==================== 工作区隔离 ====================

def test_each_task_gets_its_own_workspace(tmp_path):
    """不同任务必须在不同目录 —— 否则文件互相污染。"""
    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-001", "先做", acceptance=acceptance()))
    loop.tasks.add(Task("T-002", "后做", acceptance=acceptance()))

    ws1 = loop.workspace_for(loop.tasks.get("T-001"))
    ws2 = loop.workspace_for(loop.tasks.get("T-002"))
    assert ws1 != ws2, "两个任务共用一个工作区，文件会互相污染"
    assert ws1.parent == ws2.parent


def test_subtask_shares_ancestor_workspace(tmp_path):
    """Coder 写的代码 Tester 必须能看到 —— 子任务继承祖先工作区。

    只隔离不继承的话，协作根本不成立：各写各的目录，谁也看不见谁。
    """
    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-1", "大任务", acceptance=acceptance()))
    loop.tasks.add(Task("T-1-1", "写代码", parent="T-1", acceptance=acceptance(),
                        assignee="Coder"))
    loop.tasks.add(Task("T-1-2", "写测试", parent="T-1", acceptance=acceptance(),
                        assignee="Tester"))

    parent_ws = loop.workspace_for(loop.tasks.get("T-1"))
    assert loop.workspace_for(loop.tasks.get("T-1-1")) == parent_ws
    assert loop.workspace_for(loop.tasks.get("T-1-2")) == parent_ws


def test_unsafe_task_id_is_sanitized(tmp_path):
    """任务 ID 里的非法字符不能拼进路径 —— 否则可能指向别处。"""
    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-1/../evil", "x", acceptance=acceptance()))
    ws = loop.workspace_for(loop.tasks.get("T-1/../evil"))
    assert ".." not in ws.parts, f"路径里出现了 ..: {ws}"


# ==================== 撞上限不能被标成通过 ====================

def test_step_limit_marks_blocked_even_if_verify_passes(tmp_path, monkeypatch):
    """回归：撞了步数上限，哪怕验收恰好通过，也必须标 blocked。

    事故经过：模型 12 步都没给出可解析调用，但验收命令碰巧过了，
    任务被标成 done —— 用户看到的却是"达到单轮工具步数上限"的摘要，
    想续跑时被告知"没有可续跑的任务"。状态与事实对不上最要命。
    """
    loop = build_loop(tmp_path)
    # 模型始终输出无法解析的内容
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="我在思考，稍等", prompt_tokens=1,
                                completion_tokens=1, total_tokens=2,
                                model="test", tool_calls=[]))
    # 验收强制通过 —— 正是它掩盖了"其实没做完"
    monkeypatch.setattr(loop, "_verify", lambda task, workspace=None: (True, "ok"))

    loop.tasks.add(Task("T-001", "x", acceptance=acceptance()))
    loop.tasks.change_status("T-001", "in_progress")
    result = loop._execute_task(loop.tasks.get("T-001"))

    task = loop.tasks.get("T-001")
    assert result.ok is False
    assert task.status == "blocked", (
        f"撞了上限却被标成 {task.status}，用户事后无法续跑")
    assert task.can_resume, "撞上限应可续跑"


def test_unfinished_task_is_reported_clearly(tmp_path, monkeypatch):
    """撞上限的任务要留下原因，用户才知道该拆任务还是加步数。"""
    loop = build_loop(tmp_path)
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="思考中", prompt_tokens=1,
                                completion_tokens=1, total_tokens=2,
                                model="test", tool_calls=[]))
    monkeypatch.setattr(loop, "_verify", lambda task, workspace=None: (True, "ok"))

    loop.tasks.add(Task("T-001", "x", acceptance=acceptance()))
    result = loop.run_next()
    assert result.aborted is not None
    assert result.aborted["reason"] == "step_limit"


# ==================== 菜单 ====================

def test_menu_items_match_actions():
    """菜单里列出来的每一项都得有对应动作 —— 否则点了没反应最让人困惑。"""
    from src.ui.menu import ACTIONS, ITEMS

    keys = {key for key, _ in ITEMS} - {"0"}
    assert keys == set(ACTIONS), f"菜单与动作不一致: {keys ^ set(ACTIONS)}"
