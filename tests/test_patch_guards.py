"""补丁守卫：硬信号不可覆盖、快照断言点、A/B 观测、止损建议。"""
import json

from src.core import costing, guard
from src.core import config as cfgmod
from src.harness import snapshot
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


# ---------------- 续跑：必须新开任务预算 ----------------

def test_resume_resets_task_budget(tmp_path):
    """续跑同一任务要重置预算，否则一进轮次就又 budget_exceeded（死循环）。

    真实故障：UI-001-1 已收尾，但 blocked/budget_exceeded 反复续跑，
    每轮都在已耗尽的 guard 上立刻再撞一次上限。
    """
    from src.harness.results import RoundResult

    loop = build_loop(tmp_path)
    task = Task("T-1", "x", acceptance={"commands": []})
    task.status = "blocked"
    task.last_abort = "budget_exceeded"
    loop.tasks.add(task)
    loop.guard.tokens_used = 99_000
    loop._budget_task_id = task.id
    seen = {}

    def fake_execute(target, *args, **kwargs):
        seen["tokens"] = loop.guard.tokens_used
        return RoundResult(target.id, True, "ok", 0, 0)

    loop._execute_task = fake_execute
    loop.resume(task.id)
    assert seen["tokens"] == 0
    assert task.resume_count == 1


def test_resume_finishes_when_verify_already_passes(tmp_path):
    """已收尾但撞了预算的任务：续跑先复验，通过就 done，不再重跑模型。"""
    loop = build_loop(tmp_path)
    task = Task("T-2", "x", acceptance={"commands": ["python -c pass"]})
    loop.tasks.add(task)
    task.status = "blocked"
    task.last_abort = "budget_exceeded"
    loop._verify = lambda *a, **k: (True, "ok")

    result = loop.resume("T-2")
    assert result.ok is True
    assert task.status == "done"
    assert task.last_abort == ""
    assert "复验" in task.note


# ---------------- CHG-30：代码侧硬信号 ----------------

def test_intent_cannot_override_failed_verify(tmp_path):
    """intent 声明"测试已通过"但退出码非 0，仍必须判失败。"""
    loop = build_loop(tmp_path)
    task = Task("T-1", "x", acceptance={"commands": ["python -m pytest -q"]})
    loop.tasks.add(task)
    loop.tasks.change_status("T-1", "in_progress")

    # 模拟"模型自称通过"：把 intent 塞进工具参数不影响验收判定
    loop._run_one_round = lambda t, ctx: (
        json.dumps({"tool": "finish", "args": {
            "summary": "测试已通过",
            "intent": {"reason": "断言全绿"}}}), True)
    loop._verify = lambda t, workspace=None: (False, "FAILED tests/test_x.py")
    loop._export_result = lambda *a, **k: None
    result = loop._execute_task(task, verify=True)
    assert result.ok is False
    assert loop.tasks.get("T-1").status == "blocked"


# ---------------- CHG-20：快照里的未完成断言点 ----------------

def test_snapshot_records_assert_points_and_reason(tmp_path):
    task = Task("T-1", "做计算器",
                acceptance={"commands": ["python -m pytest -q"],
                            "assert_points": ["3*4 == 12", "除零要抛错"]})
    payload = snapshot.build(task, "step_limit", rhythm=None, reads={},
                             writes=[], thinking="卡在乘法", verify="FAILED",
                             spent_tokens=1200)
    assert payload["assert_points"] == ["3*4 == 12", "除零要抛错"]
    assert payload["reason"] == "step_limit"
    snapshot.save(tmp_path, task.id, payload)
    text = snapshot.prepare_for_resume(tmp_path, task, tmp_path)
    assert "未完成断言" in text and "3*4 == 12" in text
    assert "[引导 · 系统建议，可推翻]" in text


# ---------------- CHG-34：A/B 四项 ----------------

def test_cost_stats_reports_four_ab_metrics():
    stats = costing.CostStats()
    stats.add(costing.CallCost(role="Coder", prompt_tokens=1000,
                               completion_tokens=100, cached_tokens=800,
                               ts=1.0, elapsed_ms=2500, round_no=1))
    stats.add(costing.CallCost(role="Tester", prompt_tokens=500,
                               completion_tokens=50, cached_tokens=0,
                               ts=2.0, elapsed_ms=1500, round_no=2))
    line = stats.ab_report()
    assert "轮数 2" in line
    assert "token 1650" in line
    assert "命中" in line and "800" in line
    assert "LLM 耗时 4.0s" in line
    assert stats.to_dict()["wall_ms"] == 4000


# ---------------- CHG-16：止损建议 ----------------

def test_every_abort_reason_has_actionable_suggestion():
    reasons = ["verify_failed", "loop_detected", "group_limit", "hook_failed",
               "cost_exceeded", "step_limit", "failed_hard"]
    for reason in reasons:
        tips = guard.SUGGESTIONS.get(reason)
        assert tips, f"{reason} 没有专属建议"
        assert all(item.strip() for item in tips)
    # 现场已经拆过任务时，"让 Planner 先拆子任务"是误导，不能留在 step_limit
    assert not any("Planner" in item for item in guard.SUGGESTIONS["step_limit"])


# ---------------- CHG-27/28：验收命令也走洞表 ----------------

def test_verify_rejects_inline_python_when_hole_closed(tmp_path):
    from src.core import holes

    loop = build_loop(tmp_path)
    loop.cfg["holes"] = dict(loop.cfg.get("holes") or {}, PY_INLINE=False)
    loop._hole_state = holes.HoleState()
    ok, output = loop._run_verify_command('python -c "print(1)"', tmp_path)
    assert ok is False
    assert "PY_INLINE" in output


def test_verify_rejects_env_prefix_when_hole_closed(tmp_path):
    from src.core import holes

    loop = build_loop(tmp_path)
    loop.cfg["holes"] = dict(loop.cfg.get("holes") or {}, ENV_PREFIX=False)
    loop._hole_state = holes.HoleState()
    ok, output = loop._run_verify_command(
        'SDL_VIDEODRIVER=dummy python -c "print(1)"', tmp_path)
    assert ok is False
    assert "ENV_PREFIX" in output
