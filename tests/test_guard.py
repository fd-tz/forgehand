"""预算护栏与写权限测试：止损必须给出结构化结果，而不是一句"失败"。"""
import json

import pytest

from src.core.cache import ResultCache, cache_key
from src.core.guard import ABORT_REASONS, DEFAULT_SUGGESTION, BudgetExceeded, BudgetGuard
from src.core.tools import ToolContext, ToolError, _shrink_test_output, execute_tool


def test_token_budget_aborts_with_structure():
    """超预算要抛 BudgetExceeded，且 payload 含原因与建议。"""
    guard = BudgetGuard(per_task_tokens=100)
    with pytest.raises(BudgetExceeded) as exc:
        guard.consume_tokens(200)
    payload = exc.value.payload
    assert payload["aborted"] is True
    assert payload["reason"] == "budget_exceeded"
    assert payload["suggestions"]
    assert payload["can_continue"] is True


def test_repeated_same_error_aborts():
    """连续同错达到阈值即止损，换不同的错则不清零计数。"""
    guard = BudgetGuard(stop_on_repeat_error=3)
    guard.record_error("boom")
    guard.record_error("boom")
    with pytest.raises(BudgetExceeded) as exc:
        guard.record_error("boom")
    assert exc.value.payload["reason"] == "repeated_error"


def test_max_rounds_aborts():
    """轮次上限触发止损。"""
    guard = BudgetGuard(max_rounds=2)
    guard.next_round()
    guard.next_round()
    with pytest.raises(BudgetExceeded):
        guard.next_round()


def test_billed_calls_are_counted_separately():
    """按次计费的调用单独计数 —— 它们不耗 token 但耗钱。"""
    guard = BudgetGuard(max_billed_calls=2)
    guard.consume_call()
    guard.consume_call()
    with pytest.raises(BudgetExceeded) as exc:
        guard.consume_call()
    assert exc.value.payload["reason"] == "billed_calls_exceeded"


def test_cache_key_changes_when_content_changes(tmp_path):
    """关键：改了文件但没 commit，缓存键也必须变（v2.1 · A2）。"""
    target = tmp_path / "a.py"
    target.write_text("v1", encoding="utf-8")
    key1 = cache_key("read_file", {"path": "a.py"}, [target], tmp_path)
    target.write_text("v2-content", encoding="utf-8")
    key2 = cache_key("read_file", {"path": "a.py"}, [target], tmp_path)
    assert key1 != key2, "内容变了但缓存键没变 —— 会静默读到旧代码"


def test_cache_roundtrip(tmp_path):
    """缓存能存能取。"""
    cache = ResultCache(tmp_path / "cache")
    cache.put("k1", "value1")
    assert cache.get("k1") == "value1"


def test_externalize_over_threshold(tmp_path):
    """超过阈值的结果必须落盘，只回摘要加路径。"""
    cache = ResultCache(tmp_path / "cache")
    ext = cache.externalize("x" * 5000, threshold=2000)
    assert ext.truncated is True
    assert ext.path
    assert len(ext.summary) < 1000


def test_write_permission_enforced(tmp_path):
    """写权限由工具层硬拦截（v2.1 · A4）。"""
    ctx = ToolContext(workspace=tmp_path, role="Coder", audit_path=tmp_path / "audit.jsonl")
    with pytest.raises(ToolError, match="不能写|无权写入"):
        execute_tool("write_file", {"path": "tests/test_x.py", "content": "x"}, ctx)


def test_coder_can_write_project_dirs_but_not_tests(tmp_path):
    ctx = ToolContext(workspace=tmp_path, role="Coder", audit_path=tmp_path / "audit.jsonl")
    for ok in ("src/ok.py", "ledgerkit/exporter.py", "backend/app.py"):
        execute_tool("write_file", {"path": ok, "content": "x"}, ctx)
        assert (tmp_path / ok).is_file()
    for bad in ("tests/test_x.py", "tests/sub/evil.py"):
        with pytest.raises(ToolError):
            execute_tool("write_file", {"path": bad, "content": "x"}, ctx)


def test_every_abort_reason_has_specific_suggestions():
    """回归：所有会触发止损的 reason 都要有针对性建议，不能落到兜底文案。"""
    guard = BudgetGuard()
    for reason in ABORT_REASONS:
        tips = guard.suggestions_for(reason)
        assert tips, f"{reason} 的建议不能为空"
        assert tips != [DEFAULT_SUGGESTION], f"{reason} 落到了兜底文案，需要补具体建议"


def test_unknown_reason_falls_back_to_generic():
    """未登记的原因给兜底文案，而不是空列表或 KeyError。"""
    guard = BudgetGuard()
    assert guard.suggestions_for("no_such_reason") == [DEFAULT_SUGGESTION]

    payload = guard.abort("no_such_reason", "测试")
    assert payload["suggestions"] == [DEFAULT_SUGGESTION]
    assert payload["aborted"] is True


def test_llm_error_abort_has_actionable_advice(tmp_path):
    """回归：llm_error 是真实会触发的原因，必须给出可执行建议。

    它原先不在映射里，只能拿到兜底文案 —— 用户看到"人工介入"却不知道查什么。
    """
    from src.harness.loop import RalphLoop
    from src.core.config import DEFAULT_CONFIG

    conf = json.loads(json.dumps(DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    loop = RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")

    payload = loop.guard.abort("llm_error", "HTTP 401")
    assert payload["reason"] == "llm_error"
    assert payload["suggestions"] != [DEFAULT_SUGGESTION]
    assert any("Key" in tip for tip in payload["suggestions"])


def test_sensitive_write_rejected(tmp_path):
    """敏感文件写入一律拒绝。"""
    ctx = ToolContext(workspace=tmp_path, role="single", audit_path=tmp_path / "audit.jsonl")
    with pytest.raises(ToolError, match="敏感文件"):
        execute_tool("write_file", {"path": ".env", "content": "KEY=1"}, ctx)


def test_shrink_keeps_failure_lines():
    """测试日志压缩应保留失败相关行。"""
    raw = "\n".join([f"line {i}" for i in range(50)] + ["FAILED tests/test_a.py::test_x"])
    out = _shrink_test_output(raw)
    assert "FAILED" in out
    assert len(out.splitlines()) <= 31


# ==================== 计价与软预警 ====================

def test_cost_uses_different_prices_for_io():
    """输入输出单价不同，必须分开算 —— 只记总数就没法换算成钱。"""
    # max_cost_yuan=0 关掉按钱止损：这条测的是计价口径，
    # 不想被"费用超上限"打断（默认上限 1 元，这里正好 3 元）。
    guard = BudgetGuard(price_prompt_per_m=1.0, price_completion_per_m=2.0,
                        max_cost_yuan=0)
    guard.consume_tokens(0, prompt_tokens=1_000_000, completion_tokens=1_000_000)
    assert guard.cost_yuan == 3.0        # 1 元输入 + 2 元输出
    assert guard.tokens_used == 0        # 总数按传入值累加


def test_cost_exceeded_has_own_reason():
    """按钱止损要独立 reason —— 应对方式和 token 超支不同。

    token 超支可能是任务大；费用超支更可能是输出太多（输出单价 2 倍），
    建议必须指向 apply_patch 而不是"换更强模型"。
    """
    assert "cost_exceeded" in ABORT_REASONS
    guard = BudgetGuard(max_cost_yuan=0.001, price_prompt_per_m=1.0,
                        price_completion_per_m=2.0)
    with pytest.raises(BudgetExceeded) as exc:
        guard.consume_tokens(1000, prompt_tokens=500, completion_tokens=500)
    assert exc.value.payload["reason"] == "cost_exceeded"
    assert any("apply_patch" in s for s in exc.value.payload["suggestions"])


def test_cost_split_falls_back_when_not_provided():
    """调用点没给拆分数据时按 3:1 估算，不能静默记 0。"""
    guard = BudgetGuard()
    guard.consume_tokens(1000)
    assert guard.prompt_tokens + guard.completion_tokens == 1000
    assert guard.prompt_tokens > 0 and guard.completion_tokens > 0


def test_soft_warning_fires_once():
    """软预警只提示一次，不每轮刷屏。"""
    guard = BudgetGuard(per_task_tokens=1000, soft_warn_ratio=0.8)
    assert guard.pop_soft_warning() == ""          # 未到阈值
    guard.consume_tokens(850)
    first = guard.pop_soft_warning()
    assert first and "预算已用" in first
    assert guard.pop_soft_warning() == ""          # 第二次不再提示


def test_soft_warning_ratio_is_configurable():
    """预警线可配置，写死 0.8 会让想早提醒的人没法调。"""
    guard = BudgetGuard(per_task_tokens=1000, soft_warn_ratio=0.5)
    guard.consume_tokens(600)
    assert guard.pop_soft_warning() != ""


def test_default_budget_covers_a_full_round():
    """默认单任务预算必须够**一轮**完整做完。

    判据改过一次：原先要求"撑满 max_rounds 全部 8 轮"（≥300K），
    但那是建立在"一个预算要扛 8 轮"的旧假设上 ——
    现在每个任务独立预算，且实测最该满足的是"一轮能做完不撞墙"：
    带多文件的游戏类任务单轮实测 66K。100K 留出了余量。
    """
    from src.core.config import DEFAULT_CONFIG

    budget = DEFAULT_CONFIG["budget"]
    # 单轮实测峰值 66K，留 50% 余量
    assert budget["per_task_tokens"] >= 100_000, (
        f"默认单任务预算 {budget['per_task_tokens']} 太小，一轮都跑不完"
    )


def test_session_budget_covers_pipeline():
    """会话总额要够编排跑完 —— 多个子任务各占一份单任务预算。"""
    from src.core.config import DEFAULT_CONFIG

    budget = DEFAULT_CONFIG["budget"]
    # 编排下 Planner + 3 个子任务，各占一份
    assert budget["max_session_tokens"] >= budget["per_task_tokens"] * 4, (
        f"会话总额 {budget['max_session_tokens']} 撑不住一次编排"
    )


def test_reset_task_gives_each_task_full_budget():
    """每个任务开新预算 —— 编排下 Coder 不该只剩 Planner 剩下的。"""
    guard = BudgetGuard(per_task_tokens=1000)
    guard.consume_tokens(900)           # Planner 用掉九成
    guard.reset_task()                  # 切到 Coder
    guard.consume_tokens(900)           # 应当够用，不该撞墙
    assert guard.tokens_used == 900


def test_session_total_survives_reset():
    """会话总账不随任务清零 —— 它是防失控的兜底。"""
    guard = BudgetGuard(per_task_tokens=1000, max_session_tokens=1500)
    guard.consume_tokens(900)
    guard.reset_task()
    assert guard.session_tokens == 900
    from src.core.guard import BudgetExceeded

    try:
        guard.consume_tokens(900)       # 累计 1800 > 1500
        raise AssertionError("会话总额超支却没拦住")
    except BudgetExceeded as exc:
        assert "session_budget_exceeded" in str(exc)


def test_abort_payload_includes_cost():
    """止损报告要说清花了多少钱，而不只是 token 数。"""
    guard = BudgetGuard(per_task_tokens=100)
    guard.consume_tokens(0, prompt_tokens=1000, completion_tokens=500)
    payload = guard.abort("budget_exceeded", "测试")
    assert "cost_yuan" in payload
    assert payload["prompt_tokens"] == 1000
    assert payload["completion_tokens"] == 500
