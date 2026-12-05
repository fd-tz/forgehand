"""固定小洞（CHG-25/26/27/28）：注册表、单独开关、组合闭包、越界回归。"""
import json

import pytest

from src.core import config as cfgmod
from src.core import holes
from src.core.tools import ToolContext, ToolError, execute_tool
from src.harness.loop import RalphLoop

BINARY = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def make_ctx(tmp_path, role="single", holes_cfg=None, cache=None):
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True, exist_ok=True)
    (ws / "assets").mkdir(parents=True, exist_ok=True)
    return ToolContext(
        workspace=ws,
        role=role,
        allowed_write_paths=["src/", "tests/", "assets/"],
        cache=cache,
        holes_cfg=holes_cfg or {},
        hole_state=holes.HoleState(),
        audit_path=tmp_path / "audit.jsonl",
        task_id="T-1",
    )


def test_holes_table_has_seven_fields():
    """每条洞都要按七字段规格登记 —— 少一个字段就等于没有契约。"""
    for hole in holes.HOLES.values():
        for field in ("id", "trigger", "target", "shape", "side_effect",
                      "allowed_with", "audit", "enabled"):
            assert getattr(hole, field) not in ("", None)


def test_default_minimum_set_is_open():
    open_ids = {item.id for item in holes.HOLES.values() if item.enabled}
    assert {holes.ASSETS_WRITE, holes.ENV_PREFIX, holes.EXT_RETRIEVE} <= open_ids


def test_disabled_hole_denies_and_can_be_reopened(tmp_path):
    """关掉某洞后对应调用必被拒；再打开又能写（不回转权限逻辑）。"""
    ctx = make_ctx(tmp_path, holes_cfg={holes.ASSETS_WRITE: False})
    with pytest.raises(ToolError) as exc:
        execute_tool("write_file", {"path": "assets/snake.png", "content": "x"}, ctx)
    assert "ASSETS_WRITE" in str(exc.value)

    ctx2 = make_ctx(tmp_path, holes_cfg={holes.ASSETS_WRITE: True})
    out = execute_tool("write_file", {"path": "assets/snake.png", "content": "x"}, ctx2)
    assert "已写入" in out


def test_non_asset_write_does_not_use_hole(tmp_path):
    ctx = make_ctx(tmp_path, holes_cfg={holes.ASSETS_WRITE: False})
    out = execute_tool("write_file", {"path": "src/a.py", "content": "x = 1\n"}, ctx)
    assert "已写入" in out
    assert ctx.last_meta.get("hole") in ("", None)


def test_binary_asset_read_is_refused(tmp_path):
    ctx = make_ctx(tmp_path)
    target = ctx.workspace / "assets" / "snake.png"
    target.write_bytes(BINARY)
    with pytest.raises(ToolError):
        execute_tool("read_file", {"path": "assets/snake.png"}, ctx)


def test_ext_retrieve_requires_hole(tmp_path):
    """取回通道也是洞：关掉后不能再从 .agent_cache 读全文。"""
    from src.core.cache import ResultCache

    cache = ResultCache(tmp_path / ".agent_cache")
    (cache.dir / "ext-abc123.txt").write_text("全文", encoding="utf-8")
    ctx = make_ctx(tmp_path, cache=cache,
                   holes_cfg={holes.EXT_RETRIEVE: False})
    with pytest.raises(ToolError) as exc:
        execute_tool("read_file", {"path": "ext-abc123.txt"}, ctx)
    assert "EXT_RETRIEVE" in str(exc.value)


def test_registered_combo_c1_is_allowed(tmp_path):
    """C1：assets 写 + python -c 是"代码生成素材"的有意组合，必须放行。"""
    state = holes.HoleState()
    assert state.allow(holes.ASSETS_WRITE, {}) == ""
    assert state.allow(holes.PY_INLINE, {}) == ""


def test_unregistered_combo_is_denied():
    """未登记组合默认拒绝：单洞安全 ≠ 两洞叠加安全。"""
    state = holes.HoleState()
    assert state.allow(holes.LOCAL_BINARY, {}) == ""
    reason = state.allow(holes.ASSETS_WRITE, {})
    assert "未登记" in reason


def test_hole_table_command_prints_enabled(tmp_path, monkeypatch, capsys):
    """--holes 要能逐条打印开关状态（验收口径）。"""
    from src import main as mainmod

    monkeypatch.setattr(cfgmod, "load_config",
                        lambda *a, **k: dict(cfgmod.DEFAULT_CONFIG))
    assert mainmod.cmd_holes() == 0
    printed = capsys.readouterr().out
    assert "ASSETS_WRITE" in printed and "ENV_PREFIX" in printed


def test_loop_wires_hole_state(tmp_path):
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    loop = RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")
    ctx = ToolContext(workspace=tmp_path / "ws", role="single",
                      holes_cfg=dict(loop.cfg.get("holes") or {}),
                      hole_state=holes.HoleState())
    assert holes.enabled(holes.ASSETS_WRITE, ctx.holes_cfg)
