"""R29：墙钟熔断、audit 六字段、面板四项、软止损窗口。"""
import json
import time

import pytest

from src.core import config as cfgmod
from src.core.guard import BudgetExceeded, BudgetGuard
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_wall_clock_aborts_after_limit():
    guard = BudgetGuard(max_wall_minutes=10)
    guard.task_started_at = time.time() - 11 * 60
    with pytest.raises(BudgetExceeded) as exc:
        guard.check_wall_clock()
    assert exc.value.payload["reason"] == "wall_clock_exceeded"


def test_wall_clock_zero_disables_and_reset_starts_over():
    guard = BudgetGuard(max_wall_minutes=0)
    guard.task_started_at = time.time() - 999 * 60
    guard.check_wall_clock()
    guard = BudgetGuard(max_wall_minutes=10)
    guard.task_started_at = time.time() - 999 * 60
    guard.reset_task()
    guard.check_wall_clock()


def test_default_budget_has_wall_limit():
    assert cfgmod.DEFAULT_CONFIG["budget"]["max_wall_minutes"] > 0


def test_audit_has_six_fields(tmp_path):
    from src.core.tools import ToolContext, _audit

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("print(1)\n", encoding="utf-8")
    ctx = ToolContext(workspace=ws, role="single", externalize_threshold=2000,
                      audit_path=tmp_path / "audit.jsonl")
    ctx.last_meta = {"tool": "write_file", "kind": "WRITE", "file": "a.py",
                     "delta_add": 9, "delta_del": 0, "hole": "", "dup": False}
    _audit(ctx, "write_file", {"path": "a.py"}, "ok", 12)
    entry = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    for key in ("kind", "file", "content_hash", "hole", "delta", "dup"):
        assert key in entry, key
    assert entry["file"] == "a.py" and entry["delta"] == "9/0"
    assert entry["content_hash"]


def test_valid_proof_resets_dry_steps(tmp_path):
    loop = build_loop(tmp_path)
    task = Task("T-1", "x", acceptance={"commands": []})
    loop._current_task = task
    ctx = type("Ctx", (), {"role": "single", "workspace": tmp_path, "last_meta": {},
                           "allowed_write_paths": ["src/"], "cache": None})()
    loop._begin_round(task, ctx)
    loop._round_rhythm.dry_steps = 8
    loop._awaiting_proof = True
    loop._consume_self_proof({"intent": {
        "target_file": "src/a.py", "change": "把 game_over 的返回值改成 True",
        "evidence": "tests/a.py:1 expected 1 actual 0"}})
    assert loop._round_rhythm.dry_steps == 0


def test_page_shows_panel_four_items():
    from src.harness.webui_page import PAGE

    for item in ("请求", "实付", "命中", "已等"):
        assert item in PAGE, item
    assert "二级" in PAGE


def test_wall_clock_is_checked_inside_round(tmp_path, monkeypatch):
    """P1 回归：墙钟必须在轮内 LLM/工具步之间检查，不能只在 next_round 看。"""
    import time as _time

    from src.core.guard import BudgetExceeded
    from src.core.llm import ChatResult
    from src.core.tools import ToolContext

    loop = build_loop(tmp_path)
    loop.guard.max_wall_minutes = 0.001
    loop.guard.task_started_at = _time.time()

    def slow_chat(**kw):
        _time.sleep(0.06)
        return ChatResult(content="思考中", prompt_tokens=1, completion_tokens=1,
                          total_tokens=2, model="test")

    monkeypatch.setattr("src.core.llm.chat", slow_chat)
    task = Task("T-1", "x", acceptance={"commands": []})
    ctx = ToolContext(workspace=loop.workspace, role="single",
                      cache=loop.cache, externalize_threshold=2000)
    with pytest.raises(BudgetExceeded) as exc:
        loop._run_one_round(task, ctx)
    assert exc.value.payload["reason"] == "wall_clock_exceeded"
