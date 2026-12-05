"""P3 增补回归：改名、Prefix Caching、素材层、运行中控制。"""
import json
import os
from pathlib import Path

import pytest

from src import APP_NAME
from src.core import control, profile as profilemod, tools
from src.core.tools import ToolContext, ToolError
from src.harness.loop import RalphLoop, TASK_CONTEXT_HEADING
from src.harness.tasks import Task
from src.core import config as cfgmod

ROOT = Path(__file__).resolve().parents[1]


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


# ==================== 1. 改名 ====================

def test_product_name_has_single_source():
    assert APP_NAME == "Forgehand"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "forgehand"' in pyproject
    assert 'forgehand = "src.main:main"' in pyproject
    # 旧命令名必须保留为别名，已有脚本 / 快捷方式不能因为改名直接失效
    assert 'agentforge = "src.main:main"' in pyproject


def test_launcher_script_exists():
    """双击启动是给不懂编程的创作者的最低门槛（C-11）。"""
    launcher = ROOT / "启动.bat"
    assert launcher.is_file()
    text = launcher.read_text(encoding="utf-8")
    assert "python -m src.main" in text
    assert "pause" in text.lower()


# ==================== 2. Prefix Caching ====================

def test_stable_prompt_prefix_is_before_task_context(tmp_path):
    """task_title / acceptance 必须放在稳定规则之后，否则前缀缓存全废。"""
    loop = build_loop(tmp_path)
    task_a = Task("T-1", "任务甲", acceptance={"commands": ["python -m pytest tests/ -q"]})
    task_b = Task("T-2", "任务乙", acceptance={"commands": ["python -m pytest tests/ -q"]})

    prompt_a = loop._system_prompt(task_a, "Coder")
    prompt_b = loop._system_prompt(task_b, "Coder")
    common = os.path.commonprefix([prompt_a, prompt_b])

    heading = prompt_a.index(TASK_CONTEXT_HEADING)
    assert len(common) >= heading, "稳定规则层没有形成可缓存的前缀"
    assert "任务甲" not in common
    assert len(common) > 300, "稳定层太短，缓存收益有限"


def test_user_message_does_not_repeat_acceptance(tmp_path):
    """system 已带验收标准，user 再发一遍就是每步白付一次输入 token。"""
    loop = build_loop(tmp_path)
    task = Task("T-1", "做一个贪吃蛇",
                acceptance={"commands": ["python -m pytest tests/ -q"],
                            "assert_points": ["有 Snake 类"]})
    captured = {}

    def fake_call(task, role):
        captured["messages"] = [dict(m) for m in loop.history]
        raise RuntimeError("stop after capture")

    loop._call_model = fake_call
    from src.core.tools import ToolContext

    ctx = ToolContext(workspace=loop.workspace, role="single")
    with pytest.raises(RuntimeError, match="stop after capture"):
        loop._run_one_round(task, ctx)
    user = captured["messages"][1]["content"]
    assert "有 Snake 类" not in user
    assert "验收标准" not in user


# ==================== 3. 素材层 ====================

def test_assets_is_writable_for_single_and_coder(tmp_path):
    for role in ("single", "Coder"):
        ctx = ToolContext(workspace=tmp_path, role=role,
                          audit_path=tmp_path / "audit.jsonl")
        assert tools._check_write_permission(ctx, "assets/hero.obj") == "assets/hero.obj"


def test_tester_still_cannot_write_assets(tmp_path):
    ctx = ToolContext(workspace=tmp_path, role="Tester",
                      audit_path=tmp_path / "audit.jsonl")
    with pytest.raises(ToolError, match="无权写入"):
        tools._check_write_permission(ctx, "assets/hero.obj")


def test_binary_asset_is_rejected_by_read_file(tmp_path):
    """二进制素材只给路径；read_file 必须给明确拒绝，而不是乱码。"""
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "hero.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
    ctx = ToolContext(workspace=tmp_path, role="single",
                      audit_path=tmp_path / "audit.jsonl")
    with pytest.raises(ToolError, match="二进制素材"):
        tools.tool_read_file(ctx, {"path": "assets/hero.png"})


def test_obj_is_still_text_writable(tmp_path):
    ctx = ToolContext(workspace=tmp_path, role="single",
                      audit_path=tmp_path / "audit.jsonl")
    tools.tool_write_file(ctx, {"path": "assets/box.obj",
                                "content": "v 0 0 0\nv 1 0 0\n"})
    assert (tmp_path / "assets" / "box.obj").is_file()


def test_code_profile_creates_assets_skeleton(tmp_path):
    loop = build_loop(tmp_path)
    ws = tmp_path / "ws"
    loop._ensure_skeleton(ws, profilemod.CODE_PROFILE)
    assert (ws / "assets").is_dir()


# ==================== 4. 运行中控制 ====================

def test_control_channel_roundtrip(tmp_path):
    channel = control.ControlChannel(tmp_path)
    channel.set_paused(True)
    channel.add_instruction("不要改 tests/")
    channel.add_instruction("  ")
    state = channel.read()
    assert state.paused is True
    assert state.instructions == ["不要改 tests/"]
    assert channel.take_instructions() == ["不要改 tests/"]
    assert channel.read().instructions == []
    channel.set_paused(False)
    assert channel.read().paused is False


def test_loop_injects_instruction(tmp_path):
    loop = build_loop(tmp_path)
    loop.history = [{"role": "system", "content": "sys"}]
    loop.control.add_instruction("优先修渲染")
    loop._respect_control()
    assert any("优先修渲染" in m["content"] for m in loop.history
               if m["role"] == "user")


def test_loop_resumes_after_pause(tmp_path, monkeypatch):
    loop = build_loop(tmp_path)
    loop._control_poll_seconds = 0
    loop.control.set_paused(True)
    reads = {"n": 0}
    original = loop.control.read

    def fake_read():
        reads["n"] += 1
        state = original()
        if reads["n"] >= 2 and state.paused:
            state.paused = False
            loop.control._write(state)     # 直接写回，避免再次进入被替换的 read()
        return state

    monkeypatch.setattr(loop.control, "read", fake_read)
    monkeypatch.setattr("src.harness.loop.time.sleep", lambda *_: None)
    loop.history = []
    loop._respect_control()
    assert reads["n"] >= 2, "暂停期间必须持续轮询，不能直接跳过"
