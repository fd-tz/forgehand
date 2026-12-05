"""计费系统回归 —— 让"省了"可以被证明，而不是靠感觉。

覆盖：
1. 单次调用的成本与命中率（缓存部分按一折计）
2. 汇总的每百万单价（对标主流 harness 的 ¥0.11/M）
3. 整体命中率按**总量**算，不是各次命中率的平均
4. A/B 对比输出
5. 剩余小项：max_tokens 封顶、acceptance 紧凑、经验库截短、pytest 加速
"""
import json

import pytest

from src.core.costing import CallCost, CostStats, compare

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


# ==================== 1. 单次调用 ====================

def test_call_cost_counts_cache_at_discount():
    """命中部分按一折计 —— 这是缓存省钱的全部来源。"""
    call = CallCost(prompt_tokens=1000, completion_tokens=0, cached_tokens=1000)
    # 全命中：1000 × 1.0 × 0.1 / 1e6 = 0.0001
    assert abs(call.cost() - 0.0001) < 1e-9


def test_call_cost_full_price_when_no_cache():
    call = CallCost(prompt_tokens=1000, completion_tokens=1000)
    # 1000×1.0 + 1000×2.0 = 3000 → 0.003
    assert abs(call.cost() - 0.003) < 1e-9


def test_hit_ratio_zero_when_no_prompt():
    """分母为 0 时给 0，不假装 100%。"""
    assert CallCost().hit_ratio == 0.0


def test_cached_capped_by_prompt():
    """命中数不可能超过输入数 —— 服务端异常时不能算成负成本。"""
    call = CallCost(prompt_tokens=100, cached_tokens=999)
    assert call.cost() >= 0


def test_total_defaults_to_sum():
    call = CallCost(prompt_tokens=10, completion_tokens=5)
    assert call.total_tokens == 15


# ==================== 2. 汇总 ====================

def test_per_million_reflects_efficiency():
    """每百万单价：这是最能说明效率的指标。"""
    cheap = CostStats()
    cheap.add(CallCost(prompt_tokens=1_000_000, completion_tokens=0,
                       cached_tokens=960_000))
    assert cheap.per_million < 0.2, "96% 命中应远低于 ¥1/M"

    expensive = CostStats()
    expensive.add(CallCost(prompt_tokens=1_000_000, completion_tokens=0,
                           cached_tokens=0))
    assert abs(expensive.per_million - 1.0) < 0.01


def test_overall_hit_ratio_is_weighted_not_averaged():
    """整体命中率按总量算。

    平均值会被小调用拉平：一次 100 token 全命中 + 一次 20000 全未命中，
    平均是 50%，但钱是按 20000 未命中付的 —— 那个 50% 完全误导人。
    """
    stats = CostStats()
    stats.add(CallCost(prompt_tokens=100, cached_tokens=100))
    stats.add(CallCost(prompt_tokens=9900, cached_tokens=0))
    assert stats.hit_ratio < 0.02      # 真实 1%，不是平均的 50%
    avg = sum(c.hit_ratio for c in stats.calls) / len(stats.calls)
    assert abs(avg - 0.5) < 0.01       # 平均值确实是 50%（错的那个数）


def test_top_calls_finds_expensive_steps():
    """最贵的几步 —— 优化该从这几刀下手。"""
    stats = CostStats()
    for n in (100, 9000, 300, 7000):
        stats.add(CallCost(prompt_tokens=n))
    top = stats.top_calls(2)
    assert [c.prompt_tokens for c in top] == [9000, 7000]


def test_report_is_readable():
    stats = CostStats()
    stats.add(CallCost(role="Coder", prompt_tokens=1000, completion_tokens=200))
    text = stats.report()
    assert "缓存命中" in text and "每百万单价" in text
    assert "Coder" in text


def test_stats_roundtrip(tmp_path):
    stats = CostStats()
    stats.add(CallCost(prompt_tokens=500, completion_tokens=100, cached_tokens=200))
    saved = stats.save(tmp_path / "cost.json")
    raw = json.loads(saved.read_text(encoding="utf-8"))
    assert raw["total_tokens"] == 600
    assert raw["cached_tokens"] == 200


# ==================== 3. A/B 对比 ====================

def test_compare_shows_improvement():
    before = CostStats()
    before.add(CallCost(prompt_tokens=50000, completion_tokens=5000))
    after = CostStats()
    after.add(CallCost(prompt_tokens=20000, completion_tokens=2000,
                       cached_tokens=16000))
    text = compare(before, after)
    assert "优化前" in text and "优化后" in text
    # 优化后 token 更少、单价更低
    assert after.total_tokens < before.total_tokens
    assert after.per_million < before.per_million


# ==================== 4. 剩余小项 ====================

def test_max_tokens_is_capped(monkeypatch):
    """completion 无上限是隐性成本 —— 模型乱写时钱直接漏掉。"""
    import src.core.llm as llm

    captured = {}

    class R:
        def read(self):
            return json.dumps({"choices": [{"message": {"content": "ok"}}],
                               "usage": {"total_tokens": 5}}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(llm.urllib.request, "urlopen",
                        lambda req, timeout=None: (captured.update(
                            json.loads(req.data.decode())), R())[1])
    llm.chat([{"role": "user", "content": "hi"}], "sk", max_tokens=4096)
    assert captured["max_tokens"] == 4096


def test_max_tokens_absent_when_zero(monkeypatch):
    """没配置就不设 —— 交给服务端默认值，不擅自替用户决定。"""
    import src.core.llm as llm

    captured = {}

    class R:
        def read(self):
            return json.dumps({"choices": [{"message": {"content": "ok"}}],
                               "usage": {"total_tokens": 5}}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(llm.urllib.request, "urlopen",
                        lambda req, timeout=None: (captured.update(
                            json.loads(req.data.decode())), R())[1])
    llm.chat([{"role": "user", "content": "hi"}], "sk")
    assert "max_tokens" not in captured


def test_acceptance_is_compact():
    """验收标准每次重发：indent=2 的空格换行全是白付的 token。"""
    import src.harness.loop as loopmod
    src = loopmod.__file__
    with open(src, encoding="utf-8") as fh:
        text = fh.read()
    assert 'json.dumps(task.acceptance, ensure_ascii=False,' in text
    assert 'separators=(",", ":")' in text or "separators=(',', ':')" in text


def test_lessons_budget_is_small():
    """经验库每次重发：3 条 + 400 字符足够起提醒作用。"""
    import inspect
    from src.core.context import lessons_for_role
    sig = inspect.signature(lessons_for_role)
    assert sig.parameters["recent"].default <= 3
    assert sig.parameters["max_chars"].default <= 400


def test_pytest_speedup_applies_flags():
    from src.harness.verify import speed_up_pytest
    out = speed_up_pytest("python -m pytest tests/")
    assert "-x" in out and "--no-header" in out and "--lf" not in out


def test_pytest_speedup_respects_user_flags():
    """用户自己带了 -k / -x 就不改 —— 擅自改语义比慢一点更糟。"""
    from src.harness.verify import speed_up_pytest
    assert speed_up_pytest("python -m pytest -k slow") == "python -m pytest -k slow"
    assert speed_up_pytest("python -m pytest -x") == "python -m pytest -x"


def test_pytest_speedup_leaves_other_commands():
    from src.harness.verify import speed_up_pytest
    assert speed_up_pytest("python -m ruff check src/") == "python -m ruff check src/"


# ==================== 5. CLI ====================

def test_cost_command_rejects_mixing():
    from src import main as mainmod
    args = mainmod.argparse.Namespace(
        description=None, init=False, set_key=False, status=False,
        run=True, all=False, version=False, resume=None, pipeline=None,
        logs=False, cost=True)
    msg = mainmod.validate_args(args)
    assert msg and "cost" in msg


def test_cost_command_alone_is_allowed():
    from src import main as mainmod
    args = mainmod.argparse.Namespace(
        description=None, init=False, set_key=False, status=False,
        run=False, all=False, version=False, resume=None, pipeline=None,
        logs=False, cost=True)
    assert mainmod.validate_args(args) is None
