"""TaskProfile 场景配置测试。

要守住的边界：
- P1 只做抽取，**code 场景的行为必须与之前完全一致**（这是回归底线）；
- 换场景只需加一个 json / md，不改 Python；
- 配置写坏、文件丢失时不能让任务起不来；
- 模板缺失时兜底必须自带全部占位符 —— 否则注入的内容全丢，
  而且表面上看不出来（这个坑第一版就踩了）。
"""
import json

from src.core import profile as pf


def acceptance():
    return {"commands": ["python -m pytest tests/ -q"], "assert_points": ["x"]}


# ==================== 1. 内置 code 场景 ====================

def test_code_profile_matches_legacy_behavior():
    """code 场景的可写路径：P3 起额外开放 assets/ 给 single 与 Coder。"""
    profile = pf.CODE_PROFILE
    coder = profile.write_permission_for("Coder")
    assert coder == ["*"]          # 任意项目目录可写；tests/ 由工具层单独拒绝
    assert profile.write_permission_for("Tester") == ["tests/"]
    assert profile.write_permission_for("Reviewer") == []
    assert profile.write_permission_for("Planner") == []
    single = profile.write_permission_for("single")
    assert single == ["*"]


def test_unknown_role_gets_no_permission():
    """没配的角色一律零权限 —— 宁可都拒绝也不默认放开。"""
    assert pf.CODE_PROFILE.write_permission_for("Nobody") == []


def test_code_profile_verify_and_linter():
    assert pf.CODE_PROFILE.verify_method == "commands"
    assert pf.CODE_PROFILE.linter == "ai_lint"


def test_default_profile_is_code():
    assert pf.DEFAULT_PROFILE == "code"
    assert "code" in pf.BUILTIN_PROFILES


# ==================== 2. 从文件加载（换场景不改代码） ====================

def test_load_from_file_overrides(tmp_path):
    """用户想改可写路径，加个 json 就行，不用改 Python。"""
    (tmp_path / pf.PROFILE_DIR_NAME).mkdir(parents=True)
    (tmp_path / pf.PROFILE_DIR_NAME / "code.json").write_text(
        json.dumps({"write_permissions": {"Coder": ["lib/"]}}), encoding="utf-8")
    loaded = pf.load_profile(tmp_path, "code")
    assert loaded.write_permission_for("Coder") == ["lib/"]


def test_unknown_profile_falls_back(tmp_path):
    """场景没定义时不能崩 —— 用默认字段撑住。"""
    loaded = pf.load_profile(tmp_path, "podcast")     # 确实不存在的场景
    assert loaded.name == "podcast"
    assert loaded.verify_method == "commands"     # 内置默认值兜底


def test_research_is_now_builtin(tmp_path):
    """P2 起 research / writing 是内置场景，不再落到默认字段。"""
    assert pf.load_profile(tmp_path, "research").verify_method == "llm_judge"
    assert pf.load_profile(tmp_path, "writing").linter == "repetition"


def test_broken_json_does_not_crash(tmp_path):
    """配置写坏不该让任务起不来。"""
    (tmp_path / pf.PROFILE_DIR_NAME).mkdir(parents=True)
    (tmp_path / pf.PROFILE_DIR_NAME / "code.json").write_text("{ 坏掉的", encoding="utf-8")
    assert pf.load_profile(tmp_path, "code").name == "code"


def test_roundtrip():
    profile = pf.CODE_PROFILE
    assert pf.TaskProfile(**profile.to_dict()) == profile


# ==================== 3. prompt 模板 ====================

def test_template_file_is_used(tmp_path):
    (tmp_path / pf.PROMPT_DIR_NAME).mkdir(parents=True)
    (tmp_path / pf.PROMPT_DIR_NAME / "code_agent.md").write_text(
        "模板: {task_title} / {hard_rules}", encoding="utf-8")
    text = pf.load_prompt_template(tmp_path, pf.CODE_PROFILE)
    assert text == "模板: {task_title} / {hard_rules}"


def test_fallback_template_has_all_placeholders(tmp_path):
    """模板全丢时兜底必须自带全部占位符。

    以前退回一个短 prompt，lessons / hard_rules 没处注入，
    模型等于失去所有约束，而且表面上完全看不出来。
    """
    text = pf.load_prompt_template(tmp_path, pf.CODE_PROFILE)
    for key in pf.REQUIRED_PLACEHOLDERS:
        assert f"{{{key}}}" in text, f"兜底模板缺必需占位符 {key}"


def test_render_replaces_all():
    out = pf.render_template("{task_id}|{task_title}|{acceptance}",
                             task_id="T-1", task_title="写报告", acceptance="{}")
    assert out == "T-1|写报告|{}"


def test_render_missing_value_becomes_empty():
    """漏填一个键不该崩 —— 用户自己写模板时很容易漏。"""
    assert pf.render_template("A{task_id}B") == "AB"


def test_render_leaves_unknown_placeholder_alone():
    """未知占位符保持原样，方便发现模板写错。"""
    assert "{unknown}" in pf.render_template("{unknown}")


# ==================== 4. 目录初始化 ====================

def test_ensure_dirs(tmp_path):
    pf.ensure_profile_dirs(tmp_path)
    assert (tmp_path / pf.PROFILE_DIR_NAME).is_dir()
    assert (tmp_path / pf.PROMPT_DIR_NAME).is_dir()


# ==================== 5. 集成：loop 真的用上了 profile ====================

def test_loop_uses_profile_template(tmp_path):
    """loop 的 prompt 必须来自模板文件，不是 Python 硬编码。"""
    from src.core import config as cfgmod
    from src.harness.loop import RalphLoop
    from src.harness.tasks import Task

    (tmp_path / pf.PROMPT_DIR_NAME).mkdir(parents=True)
    (tmp_path / pf.PROMPT_DIR_NAME / "code_agent.md").write_text(
        "自定义模板 {task_title} 规则={hard_rules}", encoding="utf-8")

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    loop = RalphLoop(conf, tmp_path, "sk")
    task = Task("T-1", "写个计算器", acceptance=acceptance())
    prompt = loop._system_prompt(task, "Coder")
    assert "自定义模板" in prompt
    assert "写个计算器" in prompt
    assert "项目内除 tests/ 外" in prompt       # 可写路径被注入


def test_loop_permissions_come_from_profile(tmp_path):
    """可写路径来自 profile，不是代码常量。"""
    from src.core import config as cfgmod
    from src.harness.loop import RalphLoop

    (tmp_path / pf.PROFILE_DIR_NAME).mkdir(parents=True)
    (tmp_path / pf.PROFILE_DIR_NAME / "code.json").write_text(
        json.dumps({"write_permissions": {"Coder": ["lib/"]}}), encoding="utf-8")

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    loop = RalphLoop(conf, tmp_path, "sk")
    assert loop.profile.write_permission_for("Coder") == ["lib/"]


def test_hard_rules_mention_role(tmp_path):
    from src.core import config as cfgmod
    from src.harness.loop import RalphLoop

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    loop = RalphLoop(conf, tmp_path, "sk")
    rules = loop._hard_rules("Coder", ["src/"])
    assert "Coder" in rules
    assert "src/" in rules
