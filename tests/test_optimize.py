"""成本优化回归（照 agent_forge_optimize_demo.py 的 6 个改造点实施）。

背景：离线模拟显示 token −73%、费用 −72%、墙钟 −59%（上限估计）。
本文件锁住已落地的几刀：

1. 工具表按"角色 + 联网开关 + 场景 profile"裁剪（此前 single 拿全量 730 token）
2. `apply_patch`：输出侧最大一刀（整文件 165 token → patch 33 token）
3. 一轮执行**全部** tool_calls（此前只取第 0 个，另外几个只能下一轮重发）
4. `ResultCache` 接上：未变化的文件返回短标记，不再塞全文
5. `compact_at` 接线 + 目标 60K→24K（此前是死配置，实际 20K token 才压）
6. `max_cost_yuan` 按钱止损（此前也是死配置，只有 token 上限真拦）
"""
import json

import pytest

from src.core.guard import BudgetExceeded, BudgetGuard
from src.core.tools import (REGISTRY, TOOLS, ToolContext, ToolError,
                            apply_patch, tool_apply_patch, tools_for_role)
from src.core.cache import ResultCache

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


class _NullLogger:
    """测试桩：_compact 压缩后会记一条日志。"""
    def __getattr__(self, name):
        return lambda *a, **k: None


def make_ctx(tmp_path, role="single"):
    from src.core.guard import BudgetGuard
    return ToolContext(
        workspace=tmp_path / "ws", role=role,
        cache=ResultCache(tmp_path / ".agent_cache", max_dir_mb=10),
        sandbox_cfg={}, guard=BudgetGuard(),
    )


# ==================== 1. 工具表裁剪 ====================

def test_single_no_longer_gets_planner_only_tool():
    """single 不该拿 propose_subtasks —— 只有 Planner 能调，调了必然报错。

    这是有意的语义变更：以前 single 拿全量 8 个。工具表每次调用都要重发，
    多一个就多一份 token，而"给了必错的工具"是纯粹的浪费。
    """
    names = {t["function"]["name"] for t in tools_for_role("single")}
    assert "propose_subtasks" not in names


def test_web_tools_respect_enabled_flag():
    on = {t["function"]["name"] for t in tools_for_role("Coder", web_enabled=True)}
    off = {t["function"]["name"] for t in tools_for_role("Coder", web_enabled=False)}
    assert {"web_search", "web_fetch"} <= on
    assert not ({"web_search", "web_fetch"} & off)
    assert len(off) < len(on), "关掉联网就该少发几个 schema"


def test_profile_allowed_only_narrows():
    """profile 的 allowed_tools 只能收窄，不能把角色没有的工具加回来。"""
    picked = tools_for_role("Coder", web_enabled=False,
                            allowed={"read_file", "write_file", "run_tests"})
    names = {t["function"]["name"] for t in picked}
    assert names == {"read_file", "write_file", "run_tests"}
    # 角色根本没有的，profile 说了也不该出现
    assert "propose_subtasks" not in names


def test_tools_are_never_empty():
    """收窄到没有时至少保留 finish，否则模型无法收尾。"""
    picked = tools_for_role("Coder", web_enabled=False, allowed={"nonexistent"})
    assert picked
    assert picked[0]["function"]["name"] == "finish"


# ==================== 2. apply_patch ====================

def test_apply_patch_replaces_once():
    text = "def f():\n    x = 1\n    return x\n"
    assert apply_patch(text, "    x = 1", "    x = 2") == \
        "def f():\n    x = 2\n    return x\n"


def test_apply_patch_requires_unique_old():
    """不唯一就拒绝 —— 这是可靠性的全部来源。

    "替换第一个"或"全部替换"两种行为都不可预测，
    模型也无法从结果里学到正确用法。
    """
    with pytest.raises(ToolError, match="出现 2 次"):
        apply_patch("a\na\n", "a", "b")


def test_apply_patch_rejects_missing_old():
    with pytest.raises(ToolError, match="未找到"):
        apply_patch("abc", "zzz", "b")
    with pytest.raises(ToolError, match="不能为空"):
        apply_patch("abc", "", "b")


def test_apply_patch_is_much_cheaper_than_rewrite():
    """输出侧：patch 只传改动的那几行。

    输出单价是输入的 2 倍，所以省输出比省输入更值钱。
    """
    original = "def move(self):\n" + "    ...\n" * 60
    patch_args = {"path": "a.py",
                  "old_string": "def move(self):\n",
                  "new_string": "def move(self):\n    if self.paused:\n        return\n"}
    assert len(json.dumps(patch_args)) < len(original) // 2


def test_tool_apply_patch_writes_and_reports_delta(tmp_path):
    ctx = make_ctx(tmp_path, "Coder")
    (tmp_path / "ws" / "src").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ws" / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    out = tool_apply_patch(ctx, {"path": "src/a.py", "old_string": "x = 1",
                                 "new_string": "x = 2"})
    assert (tmp_path / "ws" / "src" / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert "已修改" in out


def test_apply_patch_respects_write_permission(tmp_path):
    """Reviewer 没有写工具，apply_patch 也必须拦住。"""
    ctx = make_ctx(tmp_path, "Reviewer")
    with pytest.raises(ToolError, match="无权写入"):
        tool_apply_patch(ctx, {"path": "src/a.py", "old_string": "a",
                               "new_string": "b"})


def test_apply_patch_registered():
    assert "apply_patch" in REGISTRY
    assert any(t["function"]["name"] == "apply_patch" for t in TOOLS)


# ==================== 3. 多 tool_calls 一轮执行 ====================

def test_all_tool_calls_executed_in_one_round(tmp_path, monkeypatch):
    """模型一次给 3 个调用时必须全部执行，不能只跑第一个。

    只跑第一个的话另外两个只能下一轮再要，而下一轮要把整个历史重发。
    """
    import sys
    sys.path.insert(0, str(tmp_path))
    from src.harness.loop import RalphLoop

    class FakeResult:
        content = ""
        tool_calls = [{"id": "1", "name": "read_file", "arguments": "{}"},
                      {"id": "2", "name": "read_file", "arguments": "{}"},
                      {"id": "3", "name": "read_file", "arguments": "{}"}]
        prompt_tokens = completion_tokens = total_tokens = 1
        cached_tokens = 0
        model = "m"

    loop = object.__new__(RalphLoop)
    loop.history = []
    loop.progress = None
    loop.cfg = {"sandbox": {}, "web": {"enabled": False}}

    executed = []
    loop._emit = lambda *a, **k: None
    loop._exec_and_record = lambda name, args, ctx: (executed.append(name), "ok")[1]

    done = loop._append_official_tool_call(FakeResult(), None)
    assert done is None
    assert len(executed) == 3, f"只执行了 {len(executed)} 个调用"
    # history 里 1 条 assistant + 3 条 tool，id 要对得上
    assert sum(1 for m in loop.history if m["role"] == "tool") == 3
    ids = [c["id"] for c in loop.history[0]["tool_calls"]]
    assert ids == ["1", "2", "3"]


def test_finish_still_stops_immediately(tmp_path):
    """finish 仍是终止信号，不与同批的其他调用混着跑。"""
    from src.harness.loop import RalphLoop

    class FakeResult:
        content = ""
        tool_calls = [{"id": "1", "name": "read_file", "arguments": "{}"},
                      {"id": "2", "name": "finish",
                       "arguments": '{"summary": "做完了"}'}]
        prompt_tokens = completion_tokens = total_tokens = 1
        cached_tokens = 0
        model = "m"

    loop = object.__new__(RalphLoop)
    loop.history = []
    loop.progress = None
    loop._emit = lambda *a, **k: None
    ran = []
    loop._exec_and_record = lambda n, a, c: (ran.append(n), "ok")[1]

    done = loop._append_official_tool_call(FakeResult(), None)
    assert done == ("做完了", True)
    assert ran == ["read_file"], "finish 之前的不该被跳过，之后的该停"


# ==================== 4. ResultCache 接上 ====================

def test_repeated_read_returns_short_marker(tmp_path):
    """同一个文件没变化时，第二次读不该再塞全文。"""
    from src.core.tools import execute_tool
    ctx = make_ctx(tmp_path)
    (tmp_path / "ws").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ws" / "a.py").write_text("x" * 3000, encoding="utf-8")

    execute_tool("read_file", {"path": "a.py"}, ctx)
    second = execute_tool("read_file", {"path": "a.py"}, ctx)
    assert "未变化" in second
    assert len(second) < 200, "缓存命中应返回短标记"


def test_cache_is_scoped_to_current_round(tmp_path):
    """缓存是跨任务共享的，但"未变化"标记只能给**本轮读过**的对话。

    Coder 读过 src/a.py 后，Tester 是全新上下文 —— 它没见过内容，
    必须拿到全文，而不是一句"未变化"（实测确认过这个串味）。
    """
    from src.core.tools import execute_tool

    coder = make_ctx(tmp_path, "Coder")
    tester = make_ctx(tmp_path, "Tester")
    (tmp_path / "ws").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ws" / "a.py").write_text("SECRET = 1\n", encoding="utf-8")

    first = execute_tool("read_file", {"path": "a.py"}, coder)
    assert "SECRET" in first

    second = execute_tool("read_file", {"path": "a.py"}, tester)
    assert "SECRET" in second, f"Tester 只拿到标记：{second!r}"
    assert "未变化" not in second

    third = execute_tool("read_file", {"path": "a.py"}, coder)
    assert "未变化" in third


def test_cache_invalidates_on_change(tmp_path):
    from src.core.tools import execute_tool
    ctx = make_ctx(tmp_path)
    (tmp_path / "ws").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ws" / "a.py").write_text("x" * 100, encoding="utf-8")
    execute_tool("read_file", {"path": "a.py"}, ctx)
    (tmp_path / "ws" / "a.py").write_text("y" * 100, encoding="utf-8")
    again = execute_tool("read_file", {"path": "a.py"}, ctx)
    assert "未变化" not in again
    assert "y" * 10 in again


# ==================== 5. 压缩阈值接线 ====================

def test_compact_at_is_actually_used():
    """compact_at 不能是死配置 —— 60K 才压等于 20K token 都在带。"""
    from src.core.config import DEFAULT_CONFIG
    ctx_cfg = DEFAULT_CONFIG["context"]
    assert ctx_cfg["max_context_chars"] <= 24_000, "目标应压到 24K 字符"
    assert 0 < ctx_cfg["compact_at"] < 1.0


def test_compaction_triggers_at_ratio(tmp_path):
    """超过 max_context_chars × compact_at 就该压，不是等满。"""
    from src.harness.loop import RalphLoop
    import src.core.config as cfgmod

    limit = cfgmod.DEFAULT_CONFIG["context"]["max_context_chars"]
    ratio = cfgmod.DEFAULT_CONFIG["context"]["compact_at"]

    loop = object.__new__(RalphLoop)
    loop.cfg = cfgmod.DEFAULT_CONFIG
    loop.history = []
    loop.logger = _NullLogger()

    small = [{"role": "user", "content": "a" * 100}]
    assert loop._compact(small) is small, "远没到阈值，不该压"

    # 必须超过 keep_recent 才有"可压缩的历史"：
    # 只有 1 条消息时它属于最近保留区，压缩无意义（也不该压）。
    per = int(limit * ratio) // 10
    big = [{"role": "user" if i % 2 else "assistant",
            "content": "a" * per} for i in range(14)]   # 明显超过阈值
    out = loop._compact(big)
    assert out is not big
    assert len(out) < len(big), "翻篇的历史应被压成摘要"


# ==================== 6. 按钱止损 ====================

def test_cost_exceeded_stops_even_when_tokens_ok():
    """token 没超但钱超了也要拦 —— 输出单价是输入 2 倍，光看 token 拦不住。"""
    guard = BudgetGuard(per_task_tokens=1_000_000, max_cost_yuan=0.001)
    with pytest.raises(BudgetExceeded) as exc:
        guard.consume_tokens(1000, prompt_tokens=500, completion_tokens=500)
    assert exc.value.payload["reason"] == "cost_exceeded"


def test_cost_limit_disabled_when_zero():
    """max_cost_yuan=0 表示不按钱止损（只留 token 护栏）。"""
    guard = BudgetGuard(per_task_tokens=1_000_000, max_cost_yuan=0)
    guard.consume_tokens(1000, prompt_tokens=500, completion_tokens=500)
    assert guard.cost_yuan > 0
