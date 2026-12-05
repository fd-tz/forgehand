"""P1 角色编排测试：Planner → Coder → Tester → Reviewer 串行。

关键设计前提：
- 串行顺序由**任务图的依赖链**强制，不是靠"谁先写进文件"。
- Planner 只能通过 propose_subtasks 追加子任务，不能改写已有任务。
"""
import json

import pytest

from src.core.cache import ResultCache
from src.core.guard import ABORT_REASONS, SUGGESTIONS
from src.core.tools import (ToolContext, ToolError, execute_tool,
                            tools_for_role)
from src.harness.tasks import Task, TaskStore


def acceptance():
    return {"commands": ["python -m pytest tests/ -q"], "assert_points": ["断言点"]}


def build_store(tmp_path, tasks):
    store = TaskStore(tmp_path / "tasks.json")
    for task in tasks:
        store.add(task)
    return store


def make_ctx(tmp_path, role, store=None, task_id=""):
    return ToolContext(workspace=tmp_path, role=role, task_store=store,
                       task_id=task_id, cache=ResultCache(tmp_path / ".agent_cache"),
                       audit_path=tmp_path / "audit.jsonl",
                       externalize_threshold=2000)


def build_loop(tmp_path):
    from src.core import config as cfgmod
    from src.harness.loop import RalphLoop

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    conf["export"]["enabled"] = False        # 别在测试里往桌面写东西
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


# ==================== 1. step_limit 独立原因 ====================

def test_step_limit_is_registered():
    """step_limit 必须是已登记原因，否则建议会退化成兜底文案。"""
    assert "step_limit" in ABORT_REASONS
    assert "step_limit" in SUGGESTIONS


def test_step_limit_has_own_suggestions():
    """它的建议必须指向"拆任务 / 加步数"，而不是轮次或预算。

    这是把它从 max_rounds_exhausted 里拆出来的全部意义 ——
    共用 reason 会把用户导向错误的旋钮。
    """
    joined = " ".join(SUGGESTIONS["step_limit"])
    assert "MAX_TOOL_STEPS" in joined
    assert joined != " ".join(SUGGESTIONS["max_rounds_exhausted"])


# ==================== 2. Planner 产出合法子任务 ====================

SUBTASKS = [
    {"title": "实现 calculator 的四则运算", "assignee": "Coder",
     "acceptance": {"commands": ["python -m pytest tests/ -q"],
                    "assert_points": ["add/sub/mul/div 四个函数"]}},
    {"title": "为四则运算写测试", "assignee": "Tester",
     "acceptance": {"commands": ["python -m pytest tests/ -q"],
                    "assert_points": ["断言计算结果"]}},
    {"title": "审查实现与测试", "assignee": "Reviewer",
     "acceptance": {"commands": ["python -m pytest tests/ -q"],
                    "assert_points": ["没有死代码"]}},
]


def test_planner_creates_valid_subtasks(tmp_path):
    """Planner 输出的 JSON 能落成真正的子任务。"""
    store = build_store(tmp_path, [Task("T-1", "做个计算器", acceptance=acceptance())])
    ctx = make_ctx(tmp_path, "Planner", store, "T-1")

    out = execute_tool("propose_subtasks", {"subtasks": SUBTASKS}, ctx)
    assert "已创建 3 个子任务" in out

    children = store.children_of("T-1")
    assert [c.id for c in children] == ["T-1-1", "T-1-2", "T-1-3"]
    assert [c.assignee for c in children[:3]] == ["Coder", "Tester", "Reviewer"]
    assert all(c.parent == "T-1" for c in children)


def test_subtasks_are_chained_for_serial_execution(tmp_path):
    """未写 depends_on 时自动串成链 —— 串行顺序由任务图保证。"""
    store = build_store(tmp_path, [Task("T-1", "做个计算器", acceptance=acceptance())])
    ctx = make_ctx(tmp_path, "Planner", store, "T-1")
    execute_tool("propose_subtasks", {"subtasks": SUBTASKS}, ctx)

    children = store.children_of("T-1")
    assert children[0].depends_on == []
    assert children[1].depends_on == ["T-1-1"]
    assert children[2].depends_on == ["T-1-2"]


def test_non_planner_cannot_propose(tmp_path):
    """Coder 不能自己拆任务 —— 否则编排顺序会被它搅乱。"""
    store = build_store(tmp_path, [Task("T-1", "x", acceptance=acceptance())])
    ctx = make_ctx(tmp_path, "Coder", store, "T-1")
    with pytest.raises(ToolError, match="只有 Planner"):
        execute_tool("propose_subtasks", {"subtasks": SUBTASKS}, ctx)
    assert store.children_of("T-1") == []


def test_subtask_without_acceptance_is_rejected(tmp_path):
    """没有验收命令的子任务会被拒绝，且一个都不创建（不能留半截）。"""
    store = build_store(tmp_path, [Task("T-1", "x", acceptance=acceptance())])
    ctx = make_ctx(tmp_path, "Planner", store, "T-1")
    bad = [{"title": "写代码", "assignee": "Coder", "acceptance": {}}]
    with pytest.raises(ToolError, match="验收命令"):
        execute_tool("propose_subtasks", {"subtasks": bad}, ctx)
    assert store.children_of("T-1") == []


def test_subtask_bad_assignee_is_rejected(tmp_path):
    store = build_store(tmp_path, [Task("T-1", "x", acceptance=acceptance())])
    ctx = make_ctx(tmp_path, "Planner", store, "T-1")
    bad = [{"title": "写代码", "assignee": "Planner", "acceptance": acceptance()}]
    with pytest.raises(ToolError, match="assignee"):
        execute_tool("propose_subtasks", {"subtasks": bad}, ctx)


def test_subtask_unknown_dependency_is_rejected(tmp_path):
    """依赖了不存在的任务就必须当场报错 —— 否则它会永远等下去。"""
    store = build_store(tmp_path, [Task("T-1", "x", acceptance=acceptance())])
    ctx = make_ctx(tmp_path, "Planner", store, "T-1")
    bad = [{"title": "写代码", "assignee": "Coder", "acceptance": acceptance(),
            "depends_on": ["T-999"]}]
    with pytest.raises(ToolError, match="不存在的任务"):
        execute_tool("propose_subtasks", {"subtasks": bad}, ctx)


def test_too_many_subtasks_rejected(tmp_path):
    store = build_store(tmp_path, [Task("T-1", "x", acceptance=acceptance())])
    ctx = make_ctx(tmp_path, "Planner", store, "T-1")
    many = [{"title": f"步骤{i}", "assignee": "Coder", "acceptance": acceptance()}
            for i in range(20)]
    with pytest.raises(ToolError, match="最多"):
        execute_tool("propose_subtasks", {"subtasks": many}, ctx)


# ==================== 3. 工具按角色裁剪 ====================

def test_coder_does_not_see_propose_subtasks():
    names = {t["function"]["name"] for t in tools_for_role("Coder")}
    assert "propose_subtasks" not in names
    assert "write_file" in names


def test_planner_does_not_see_write_file():
    """Planner 该产出任务清单，不是代码。"""
    names = {t["function"]["name"] for t in tools_for_role("Planner")}
    assert "write_file" not in names
    assert "propose_subtasks" in names


def test_reviewer_cannot_write():
    names = {t["function"]["name"] for t in tools_for_role("Reviewer")}
    assert "write_file" not in names


def test_unregistered_role_falls_back_to_single_set():
    """未登记角色回落到 single 的工具集，而不是全量。

    这条的语义做过一次有意变更：以前 single 拿全量（8 个），
    其中包含只有 Planner 能用的 propose_subtasks —— 调了必然报错，
    白白浪费一步和一次往返。工具表每次调用都要重发，
    多一个就多一份 token，所以连 single 也一起裁。
    """
    names = {t["function"]["name"] for t in tools_for_role("nobody")}
    assert names == {t["function"]["name"] for t in tools_for_role("single")}
    assert "propose_subtasks" not in names, "不该给非 Planner 提供必然报错的工具"


def test_web_tools_dropped_when_disabled():
    """联网关着时不给 web_*：留着只会让模型去调然后收到报错。"""
    on = {t["function"]["name"] for t in tools_for_role("Coder", web_enabled=True)}
    off = {t["function"]["name"] for t in tools_for_role("Coder", web_enabled=False)}
    assert {"web_search", "web_fetch"} <= on
    assert not ({"web_search", "web_fetch"} & off)


def test_apply_patch_available_to_writers():
    """能写的角色才有 apply_patch；Reviewer 不该有写工具。"""
    assert "apply_patch" in {t["function"]["name"] for t in tools_for_role("Coder")}
    assert "apply_patch" not in {t["function"]["name"] for t in tools_for_role("Reviewer")}


# ==================== 4. 依赖阻塞 ====================

def test_dependency_blocks_start(tmp_path):
    """T-002 依赖 T-001；T-001 未 done 时 T-002 被阻塞，不能开工。"""
    store = build_store(tmp_path, [
        Task("T-001", "先做这个", acceptance=acceptance()),
        Task("T-002", "后做这个", acceptance=acceptance(), depends_on=["T-001"]),
    ])
    t2 = store.get("T-002")

    assert store.unmet_dependencies(t2) == ["T-001"]
    assert store.can_start(t2) is False
    assert store.next_pending().id == "T-001"      # 只有 T-001 可开工

    store.change_status("T-001", "in_progress")
    store.change_status("T-001", "done")

    assert store.can_start(t2) is True
    assert store.next_pending().id == "T-002"      # 依赖满足后才轮到它


def test_run_next_skips_blocked_task(tmp_path, monkeypatch):
    """端到端：依赖未满足的任务不会被 run_next 执行。"""
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c", "name": "finish",
                                             "arguments": '{"summary": "ok"}'}]))
    monkeypatch.setattr(loop, "_verify", lambda task, workspace=None: (True, "ok"))

    loop.tasks.add(Task("T-001", "先做", acceptance=acceptance()))
    loop.tasks.add(Task("T-002", "后做", acceptance=acceptance(),
                        depends_on=["T-001"]))
    loop.run_next()

    assert loop.tasks.get("T-001").status == "done"
    assert loop.tasks.get("T-002").status == "pending"    # 还没轮到，但也没失败


# ==================== 5. 串行编排端到端 ====================

def test_pipeline_runs_planner_then_children_in_order(tmp_path, monkeypatch):
    """Planner 拆任务 → Coder → Tester → Reviewer 依次执行。"""
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    calls = {"n": 0}

    def fake_chat(**kw):
        calls["n"] += 1
        # 不带 tools 的调用是 Reviewer 的审查请求，它要的是 JSON 结论
        if not kw.get("tools"):
            return ChatResult(
                content='{"verdict":"approved","coverage":"full","summary":"ok"}',
                prompt_tokens=1, completion_tokens=1, total_tokens=2,
                model="test")
        if calls["n"] == 1:                      # 第一次：Planner 拆任务
            return ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                              total_tokens=2, model="test",
                              tool_calls=[{"id": "c1", "name": "propose_subtasks",
                                           "arguments": json.dumps({"subtasks": SUBTASKS})}])
        return ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                          total_tokens=2, model="test",
                          tool_calls=[{"id": f"c{calls['n']}", "name": "finish",
                                       "arguments": json.dumps({"summary": "ok"})}])

    monkeypatch.setattr("src.core.llm.chat", fake_chat)
    monkeypatch.setattr(loop, "_verify", lambda task, workspace=None: (True, "ok"))

    loop.tasks.add(Task("T-1", "做个计算器", acceptance=acceptance()))
    # 预置一份代码：否则 Reviewer 面对空工作区会正确地判"无法审查"并阻塞。
    # 真实流程里这些文件由 Coder 轮生成，这里 mock 的模型只调 finish 不写文件。
    code_dir = loop.workspace_for(loop.tasks.get("T-1")) / "src"
    code_dir.mkdir(parents=True, exist_ok=True)
    (code_dir / "calc.py").write_text("def add(a, b):\n    return a + b\n",
                                      encoding="utf-8")
    results = loop.run_pipeline("T-1")

    # Planner 一轮 + 三个子任务各一轮
    assert len(results) == 4
    assert results[0].task_id == "T-1"             # 第一个是 Planner 轮

    children = loop.tasks.children_of("T-1")
    assert [c.assignee for c in children[:3]] == ["Coder", "Tester", "Reviewer"]
    assert all(c.status == "done" for c in children)
    assert loop.tasks.get("T-1").status == "done"   # 子任务全完成 → 父任务完成


def test_pipeline_uses_planner_role_first(tmp_path, monkeypatch):
    """Planner 轮的 ctx.role 必须是 Planner，否则 propose_subtasks 会被拒。"""
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    seen: list[str] = []

    def fake_chat(**kw):
        if not kw.get("tools"):                  # Reviewer 审查请求
            return ChatResult(content='{"verdict":"approved","coverage":"full"}',
                              prompt_tokens=1, completion_tokens=1,
                              total_tokens=2, model="test")
        if not seen:
            call = {"id": "c1", "name": "propose_subtasks",
                    "arguments": json.dumps({"subtasks": SUBTASKS[:2]})}
        else:
            call = {"id": "c2", "name": "finish", "arguments": '{"summary": "ok"}'}
        seen.append("x")
        return ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                          total_tokens=2, model="test", tool_calls=[call])

    monkeypatch.setattr("src.core.llm.chat", fake_chat)
    monkeypatch.setattr(loop, "_verify", lambda task, workspace=None: (True, "ok"))
    loop.tasks.add(Task("T-1", "x", acceptance=acceptance()))
    code_dir = loop.workspace_for(loop.tasks.get("T-1")) / "src"
    code_dir.mkdir(parents=True, exist_ok=True)
    (code_dir / "a.py").write_text("x = 1\n", encoding="utf-8")
    loop.run_pipeline("T-1")

    assert loop.tasks.children_of("T-1"), "Planner 没拆出子任务，说明角色没生效"


def test_pipeline_blocks_parent_when_planner_produces_nothing(tmp_path, monkeypatch):
    """Planner 没拆出子任务时，父任务必须标阻塞并说明原因，不能静默结束。"""
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c", "name": "finish",
                                             "arguments": '{"summary": "想不出来"}'}]))
    loop.tasks.add(Task("T-1", "x", acceptance=acceptance()))
    loop.run_pipeline("T-1")

    parent = loop.tasks.get("T-1")
    assert parent.status == "blocked"
    children = loop.tasks.children_of("T-1")
    assert [c.assignee for c in children[:3]] == ["Coder", "Tester", "Reviewer"]
    assert "子任务未全部完成" in (parent.note or "")


# ==================== 6. Reviewer 独立验收 ====================

def test_reviewer_blocked_by_partial_coverage(tmp_path, monkeypatch):
    """端到端：模型说 LGTM 但只审了一片，任务必须不放行。"""
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    loop.workspace_for(loop.tasks.get("T-1") if loop.tasks.tasks else None) \
        if loop.tasks.tasks else None

    task = Task("T-R", "审查", acceptance=acceptance(), assignee="Reviewer")
    loop.tasks.add(task)

    # 造一个足够大、需要分片的 diff
    (loop.workspace_for(task) / "src").mkdir(parents=True, exist_ok=True)
    for i in range(30):
        (loop.workspace_for(task) / "src" / f"f{i}.py").write_text(
            "\n".join(f"x_{j} = {j}" for j in range(40)), encoding="utf-8")

    # 模型一律回 LGTM + partial（诚实地说自己没看全）
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(
            content='{"verdict":"LGTM","coverage":"partial","summary":"只看了一部分"}',
            prompt_tokens=1, completion_tokens=1, total_tokens=2, model="test"))

    ok, output = loop._run_review(task, loop.workspace_for(task), "")
    assert ok is False, "partial coverage 却放行了 —— A3 失效"
    assert "partial" in output
    assert loop.last_review is not None
    assert loop.last_review.coverage == "partial"


def test_reviewer_approves_when_full_and_clean(tmp_path, monkeypatch):
    """全审完且无 blocker 时可以放行 —— 别把质量关做成一律拒绝。"""
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    task = Task("T-R", "审查", acceptance=acceptance(), assignee="Reviewer")
    loop.tasks.add(task)
    ws = loop.workspace_for(task)
    (ws / "src").mkdir(parents=True, exist_ok=True)
    (ws / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")

    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(
            content='{"verdict":"approved","coverage":"full","summary":"没问题"}',
            prompt_tokens=1, completion_tokens=1, total_tokens=2, model="test"))

    ok, output = loop._run_review(task, ws, "")
    assert ok is True
    assert loop.last_review.coverage == "full"


def test_reviewer_rejects_empty_workspace(tmp_path):
    """没有 diff 就没有可审的东西 —— 空的 LGTM 是最危险的放行。"""
    loop = build_loop(tmp_path)
    task = Task("T-R", "审查", acceptance=acceptance(), assignee="Reviewer")
    loop.tasks.add(task)
    ws = loop.workspace_for(task)
    # 工作区只有骨架，没有任何文件
    ok, output = loop._run_review(task, ws, "")
    assert ok is False
    assert "无法审查" in output


def test_review_failure_counts_as_not_reviewed(tmp_path, monkeypatch):
    """审查调用失败 = 没审，绝不能当成审过了。"""
    from src.core.llm import LLMError

    loop = build_loop(tmp_path)
    task = Task("T-R", "审查", acceptance=acceptance(), assignee="Reviewer")
    loop.tasks.add(task)
    ws = loop.workspace_for(task)
    (ws / "src").mkdir(parents=True, exist_ok=True)
    (ws / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")

    def boom(**kw):
        raise LLMError("网络断了")

    monkeypatch.setattr("src.core.llm.chat", boom)
    ok, output = loop._run_review(task, ws, "")
    assert ok is False
    assert loop.last_review.coverage == "none"


def test_pipeline_marks_parent_blocked_when_child_fails(tmp_path, monkeypatch):
    """子任务阻塞时父任务必须 blocked，不能永远停在 in_progress。"""
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    subs = [{"title": "写实现", "assignee": "Coder",
             "acceptance": {"commands": ["python -m pytest tests/ -q"],
                            "assert_points": ["x"]}},
            {"title": "写测试", "assignee": "Tester",
             "acceptance": {"commands": ["python -m pytest tests/ -q"],
                            "assert_points": ["y"]}}]

    def fake_chat(**kw):
        if not kw.get("tools"):
            return ChatResult(content='{"verdict":"approved"}', prompt_tokens=1,
                              completion_tokens=1, total_tokens=2, model="test")
        if not loop.tasks.children_of("T-1"):
            return ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                              total_tokens=2, model="test",
                              tool_calls=[{"id": "p", "name": "propose_subtasks",
                                           "arguments": json.dumps({"subtasks": subs})}])
        return ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                          total_tokens=2, model="test",
                          tool_calls=[{"id": "f", "name": "finish",
                                       "arguments": '{"summary": "done"}'}])

    monkeypatch.setattr("src.core.llm.chat", fake_chat)
    monkeypatch.setattr(loop, "_verify", lambda task, workspace=None: (False, "fail"))
    loop.tasks.add(Task("T-1", "x", acceptance=acceptance()))
    loop.run_pipeline("T-1")
    parent = loop.tasks.get("T-1")
    assert parent.status == "blocked"
    assert "子任务未全部完成" in (parent.note or "")
