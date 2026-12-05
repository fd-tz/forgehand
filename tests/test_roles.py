"""角色切换骨架测试（P1-01）。

为什么要测：写权限靠 ctx.role 判定，而 role 来自任务的 assignee。
只要"角色没传对"这一处出错，Coder 就能写 tests/、自己改验收标准 ——
写验分离这条地基就塌了，而且塌得很安静：代码能跑，测试也能绿。
"""
import json

import pytest

from src.core.cache import ResultCache
from src.core.tools import ToolContext, ToolError, execute_tool
from src.harness.tasks import Task


def make_ctx(tmp_path, role):
    return ToolContext(workspace=tmp_path, role=role,
                       cache=ResultCache(tmp_path / ".agent_cache"),
                       audit_path=tmp_path / "audit.jsonl",
                       externalize_threshold=2000)


def acceptance():
    return {"commands": ["python -m pytest tests/ -q"], "assert_points": ["x"]}


# ---------- 1. 写权限按角色分割 ----------

def test_coder_cannot_write_tests(tmp_path):
    """Coder 写 tests/ 必须被拒 —— 否则它能自己改验收标准让红灯变绿。"""
    ctx = make_ctx(tmp_path, "Coder")
    with pytest.raises(ToolError, match="不能写|无权写入"):
        execute_tool("write_file", {"path": "tests/test_a.py", "content": "x"}, ctx)


def test_coder_can_write_src(tmp_path):
    """该放的必须放得过去，否则角色化之后什么也干不了。"""
    ctx = make_ctx(tmp_path, "Coder")
    out = execute_tool("write_file", {"path": "src/a.py", "content": "x"}, ctx)
    assert "已写入" in out


def test_tester_cannot_write_src(tmp_path):
    """Tester 写 src/ 必须被拒 —— 否则它改实现迁就测试，验收就假了。"""
    ctx = make_ctx(tmp_path, "Tester")
    with pytest.raises(ToolError, match="不能写|无权写入"):
        execute_tool("write_file", {"path": "src/a.py", "content": "x"}, ctx)


def test_tester_can_write_tests(tmp_path):
    ctx = make_ctx(tmp_path, "Tester")
    out = execute_tool("write_file", {"path": "tests/test_a.py", "content": "x"}, ctx)
    assert "已写入" in out


def test_single_role_can_write_both(tmp_path):
    """P0 缺省角色仍是全能的，不能因为加了角色化就把老行为搞坏。"""
    ctx = make_ctx(tmp_path, "single")
    assert "已写入" in execute_tool(
        "write_file", {"path": "src/a.py", "content": "x"}, ctx)
    assert "已写入" in execute_tool(
        "write_file", {"path": "tests/test_a.py", "content": "x"}, ctx)


def test_unknown_role_writes_nothing(tmp_path):
    """未登记的角色一律不给写权限 —— 宁可拒绝，不可默认放行。"""
    ctx = make_ctx(tmp_path, "Stranger")
    with pytest.raises(ToolError, match="不能写|无权写入"):
        execute_tool("write_file", {"path": "src/a.py", "content": "x"}, ctx)


# ---------- 2. assignee 来自任务，不是全局 ----------

def test_task_assignee_defaults_to_single():
    """任务没写 assignee 时缺省 single，保证老任务文件照样能跑。"""
    assert Task("T-1", "x", acceptance=acceptance()).assignee == "single"
    assert Task.from_dict({"id": "T-1", "title": "x"}).assignee == "single"


def test_task_assignee_roundtrip(tmp_path):
    """assignee 必须落盘并能读回 —— 换进程执行时靠它恢复角色。"""
    task = Task("T-1", "x", acceptance=acceptance(), assignee="Coder")
    restored = Task.from_dict(task.to_dict())
    assert restored.assignee == "Coder"


def test_ctx_role_comes_from_task_assignee(tmp_path, monkeypatch):
    """端到端：任务指定 Coder，本轮 ctx.role 就必须是 Coder。

    这是本卡的核心连线 —— 权限表早就写好了，缺的只是"角色真的传进来"。
    """
    from src.core import config as cfgmod
    from src.core.llm import ChatResult
    from src.harness.loop import RalphLoop

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    loop = RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")

    # 让模型立刻收尾，避免真的调 API
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c1", "name": "finish",
                                             "arguments": '{"summary": "done"}'}]))
    monkeypatch.setattr(loop, "_verify", lambda task, workspace=None: (True, "ok"))

    loop.tasks.add(Task("T-1", "x", acceptance=acceptance(), assignee="Coder"))
    loop.run_next()

    assert loop.last_ctx is not None
    assert loop.last_ctx.role == "Coder"

    # 同一个角色下，写 tests/ 依然被拒 —— 权限是真的生效，不只是字段对了
    with pytest.raises(ToolError, match="不能写|无权写入"):
        execute_tool("write_file", {"path": "tests/x.py", "content": "x"}, loop.last_ctx)


def test_tasks_json_assignee_drives_role(tmp_path):
    """从 tasks.json 载入的任务，assignee 能正确带出来。"""
    from src.harness.tasks import TaskStore

    store = TaskStore(tmp_path / "tasks.json")
    store.add(Task("T-1", "coder 活", acceptance=acceptance(), assignee="Coder"))
    store.add(Task("T-2", "tester 活", acceptance=acceptance(), assignee="Tester"))
    store.save()

    reloaded = TaskStore(tmp_path / "tasks.json")
    assert reloaded.get("T-1").assignee == "Coder"
    assert reloaded.get("T-2").assignee == "Tester"
