"""P2 回归：场景 Profile / LLM-as-a-Judge / 文字 lint / 工具注册表拆分。

原则：全部离线。评委调用一律打桩 —— 真实 API 只在人工验证时跑，
不让测试套件依赖 Key 与网络。
"""
import json
from pathlib import Path

import pytest

from src.core import judge as judgemod
from src.core.profile import load_profile, profile_names
from src.core.textlint import check_dir, check_text
from src.core.tools import tools_for_scenario
from src.harness.tasks import Task, TaskStore


def names(schemas) -> set[str]:
    return {t["function"]["name"] for t in schemas}


# ==================== 1. 三个场景 ====================

def test_builtin_profiles_cover_three_scenarios():
    assert set(profile_names()) == {"code", "research", "writing"}
    assert load_profile(Path("."), "code").verify_method == "commands"
    assert load_profile(Path("."), "research").verify_method == "llm_judge"
    assert load_profile(Path("."), "writing").linter == "repetition"


def test_scenario_prompt_files_exist_and_have_placeholders():
    """模板必须自带注入点，否则 lessons / 硬规则没处放，而且看不出来。"""
    root = Path(__file__).resolve().parents[1]
    for name in ("research_agent.md", "writing_agent.md"):
        text = (root / ".harness" / "prompts" / name).read_text(encoding="utf-8")
        for placeholder in ("{task_id}", "{task_title}", "{acceptance}",
                            "{lessons}", "{hard_rules}"):
            assert placeholder in text, f"{name} 缺少 {placeholder}"


# ==================== 2. 工具注册表：核心 + 场景插件 ====================

def test_research_scenario_has_no_code_tools():
    picked = names(tools_for_scenario("research", "single", web_enabled=True))
    assert {"read_file", "list_files", "web_search", "web_fetch"} <= picked
    assert "write_file" not in picked
    assert "apply_patch" not in picked
    assert "run_tests" not in picked


def test_writing_scenario_has_no_test_tool():
    picked = names(tools_for_scenario("writing", "single", web_enabled=True))
    assert {"read_file", "write_file", "apply_patch", "list_files"} <= picked
    assert "run_tests" not in picked
    # 联网工具不该因为 web_enabled 就漏进写作场景
    assert "web_search" not in picked


def test_code_scenario_keeps_original_tools():
    picked = names(tools_for_scenario("code", "Coder", web_enabled=True))
    assert {"read_file", "write_file", "apply_patch", "run_tests"} <= picked


def test_scenario_plugin_only_narrows():
    """场景不能把角色没有的工具加回来（例如 Coder 不该拿到 propose_subtasks）。"""
    picked = names(tools_for_scenario("writing", "Coder",
                                     web_enabled=True,
                                     allowed={"propose_subtasks", "write_file"}))
    assert picked == {"write_file"}


# ==================== 3. Task.profile ====================

def test_task_profile_roundtrip():
    task = Task("T-1", "写一篇说明", acceptance={"commands": []},
                profile="writing")
    assert Task.from_dict(task.to_dict()).profile == "writing"
    # 老 tasks.json 没有这个字段，读回来是空串而不是崩
    assert Task.from_dict({"id": "T-2", "title": "x"}).profile == ""


def test_subtasks_inherit_parent_profile(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    store.add(Task("T-1", "调研", acceptance={"commands": []},
                   profile="research"))
    created = store.add_subtasks("T-1", [{
        "title": "查资料", "assignee": "Coder",
        "acceptance": {"commands": []},
    }])
    assert created[0].profile == "research"


# ==================== 4. 文字 lint ====================

def test_textlint_detects_duplicate_sentence():
    text = ("这是一句会被重复的完整结论句子。\n"
            "中间插入一段真正的新信息。\n"
            "这是一句会被重复的完整结论句子。\n")
    findings = check_text(text, "a.md")
    assert any(f.code == "TX001" for f in findings), findings


def test_textlint_allows_punctuation_variant():
    """只换标点不算新句子 —— 正是车轱辘话的典型写法。"""
    text = ("这个方案能显著降低成本，值得大规模推广。\n"
            "这个方案能显著降低成本，值得大规模推广！\n")
    assert any(f.code == "TX001" for f in check_text(text, "a.md"))


def test_textlint_detects_filler_density():
    text = "值得注意的是，这个方案有风险。\n" * 5
    findings = check_text(text, "a.md")
    assert any(f.code == "TX002" for f in findings), findings


def test_textlint_clean_text_has_no_findings():
    text = ("结论：把缓存命中率从 0 提到 80%，成本下降约六成。\n"
            "证据：A 组 150 万 token 花 0.17 元；B 组 60 万 token 花 0.12 元。\n")
    assert check_text(text, "a.md") == []


def test_textlint_skips_cache_dirs(tmp_path):
    (tmp_path / ".agent_cache").mkdir()
    (tmp_path / ".agent_cache" / "x.md").write_text("重复。重复。", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "ok.md").write_text("一段正常的文字。", encoding="utf-8")
    assert check_dir(tmp_path) == []


# ==================== 5. Judge 解析与材料收集 ====================

def test_judge_parses_fenced_json():
    result = judgemod.parse_judge(
        '```json\n{"score": 0.82, "verdict": "pass", '
        '"summary": "覆盖要求", "issues": []}\n```',
        min_score=0.7)
    assert result.ok is True
    assert result.score == pytest.approx(0.82)
    assert result.summary == "覆盖要求"


def test_judge_rejects_low_score_or_fail_verdict():
    low = judgemod.parse_judge('{"score": 0.5, "verdict": "pass"}', min_score=0.7)
    assert low.ok is False
    bad = judgemod.parse_judge('{"score": 0.95, "verdict": "fail"}', min_score=0.7)
    assert bad.ok is False


def test_judge_accepts_0_100_scale():
    result = judgemod.parse_judge('{"score": 85, "verdict": "pass"}', min_score=0.7)
    assert result.ok is True
    assert result.score == pytest.approx(0.85)


def test_judge_unparsable_never_passes():
    result = judgemod.parse_judge("我觉得写得不错", min_score=0.7)
    assert result.ok is False
    assert result.error


def test_collect_documents_only_text_and_skips_cache(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "report.md").write_text("正文", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("print(1)", encoding="utf-8")
    (tmp_path / ".agent_cache").mkdir()
    (tmp_path / ".agent_cache" / "x.md").write_text("缓存", encoding="utf-8")
    docs = judgemod.collect_documents(tmp_path, max_chars=1000)
    assert "docs/report.md" in docs
    assert "a.py" not in docs
    assert "缓存" not in docs


def test_collect_documents_respects_limit(tmp_path):
    (tmp_path / "a.md").write_text("x" * 500, encoding="utf-8")
    docs = judgemod.collect_documents(tmp_path, max_chars=120)
    assert len(docs) <= 160      # 截断提示本身有几十字符余量
    assert "已截断" in docs


# ==================== 6. 验收分派 ====================

def build_loop(tmp_path):
    from src.core import config as cfgmod
    from src.harness.loop import RalphLoop
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_writing_verify_uses_judge(tmp_path, monkeypatch):
    loop = build_loop(tmp_path)
    loop.profile = load_profile(tmp_path, "writing")
    ws = tmp_path / "ws"
    (ws / "docs").mkdir(parents=True)
    (ws / "docs" / "a.md").write_text("内容具体，有数字 42。", encoding="utf-8")
    task = Task("T-1", "写说明", acceptance={
        "commands": [], "assert_points": ["覆盖要求"], "judge": True})

    monkeypatch.setattr(
        "src.harness.verification.judgemod.judge_documents",
        lambda *a, **k: judgemod.JudgeResult(ok=True, score=0.9,
                                             summary="通过", total_tokens=0))
    ok, output = loop._verify(task, ws)
    assert ok is True
    assert "JUDGE 通过" in output


def test_writing_verify_blocks_on_low_judge_score(tmp_path, monkeypatch):
    loop = build_loop(tmp_path)
    loop.profile = load_profile(tmp_path, "writing")
    ws = tmp_path / "ws"
    (ws / "docs").mkdir(parents=True)
    (ws / "docs" / "a.md").write_text("内容。", encoding="utf-8")
    task = Task("T-1", "写说明", acceptance={"commands": [], "judge": True})

    monkeypatch.setattr(
        "src.harness.verification.judgemod.judge_documents",
        lambda *a, **k: judgemod.JudgeResult(ok=False, score=0.2,
                                             summary="太空泛", total_tokens=0))
    ok, output = loop._verify(task, ws)
    assert ok is False
    assert "JUDGE 未通过" in output


def test_writing_verify_runs_textlint_before_judge(tmp_path, monkeypatch):
    """文字 lint 挂了就不该再花钱调评委。"""
    loop = build_loop(tmp_path)
    loop.profile = load_profile(tmp_path, "writing")
    ws = tmp_path / "ws"
    (ws / "docs").mkdir(parents=True)
    (ws / "docs" / "a.md").write_text(
        "这是一句会重复出现的完整结论句子。\n"
        "这是一句会重复出现的完整结论句子。\n", encoding="utf-8")
    task = Task("T-1", "写说明", acceptance={"commands": [], "judge": True})
    called = []
    monkeypatch.setattr("src.harness.verification.judgemod.judge_documents",
                        lambda *a, **k: called.append(1))
    ok, output = loop._verify(task, ws)
    assert ok is False
    assert "text-lint" in output
    assert called == [], "文字检查未过却仍调用了评委"


def test_no_commands_and_no_judge_is_not_ok(tmp_path):
    loop = build_loop(tmp_path)
    task = Task("T-1", "x", acceptance={"commands": []})
    ok, output = loop._verify(task, tmp_path)
    assert ok is False
    assert "没有配置验收命令" in output


def test_ensure_skeleton_creates_scenario_writable_dirs(tmp_path):
    loop = build_loop(tmp_path)
    ws = tmp_path / "ws"
    loop._ensure_skeleton(ws, load_profile(tmp_path, "writing"))
    assert (ws / "docs").is_dir(), "写作场景没有 docs/ 目录可用"


def test_scenario_write_permission_reaches_tool_layer(tmp_path):
    """profile 说能写 docs/，工具层就必须真的放行 —— 不能只写在 prompt 里。"""
    from src.core.tools import ToolContext, ToolError, execute_tool

    ctx = ToolContext(workspace=tmp_path / "ws", role="single",
                      allowed_write_paths=["docs/"])
    out = execute_tool("write_file", {"path": "docs/a.md", "content": "正文"}, ctx)
    assert "已写入" in out
    with pytest.raises(ToolError, match="无权写入"):
        execute_tool("write_file", {"path": "src/a.py", "content": "x"}, ctx)


# ==================== 7. 端到端接线（不打真实 API） ====================

def test_default_acceptance_differs_by_profile():
    from src.main import default_acceptance
    code = default_acceptance("code")
    writing = default_acceptance("writing")
    assert code["commands"], "代码场景必须跑 pytest/ruff"
    assert writing["commands"] == []
    assert writing["judge"] is True


def test_writing_pipeline_is_single_round(tmp_path):
    """写作/调研是原子任务，不该硬套 Planner → Coder → Tester → Reviewer。"""
    from src.harness.results import RoundResult

    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-1", "写一篇说明", profile="writing",
                        acceptance={"commands": [], "judge": True}))
    calls = []

    def fake_execute(task, **kwargs):
        calls.append((task.id, kwargs))
        return RoundResult(task.id, True, "ok", 1, 10)

    loop._execute_task = fake_execute
    results = loop.run_pipeline("T-1")
    assert len(results) == 1
    assert calls and calls[0][0] == "T-1"
    assert "role_override" not in calls[0][1], "写作任务不该进 Planner 轮"


def test_execute_task_picks_profile_from_task(tmp_path, monkeypatch):
    """任务写了 profile，本轮就必须用那个场景的工具/验收/目录。"""
    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-1", "写说明", profile="writing",
                        acceptance={"commands": [], "judge": True}))
    monkeypatch.setattr(loop, "_run_one_round", lambda task, ctx: ("ok", True))
    monkeypatch.setattr(loop, "_verify", lambda task, workspace=None: (True, "ok"))
    loop.run_next()

    assert loop.profile.name == "writing"
    ws = loop.workspace_for(loop.tasks.get("T-1"))
    assert (ws / "docs").is_dir()

