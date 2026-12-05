"""安全与可靠性回归（来自一轮外部审查，全部实测确认过）。

背景：审查报告指出 4 个真问题，本文件逐条锁住：

1. **写权限可被 `..` 绕过**：Coder 写 `src/../tests/evil.py` 能通过
   `src/` 前缀检查，实际落到 tests/ —— 击穿"Coder 不能改测试"的地基。
   原测试只覆盖了规范路径，没覆盖这种写法。
2. **外置文件回读死循环**：读 ext-A.txt 又外置成 ext-B.txt，
   模型永远拿不到全文，只会追着新路径烧预算。
3. **未预期异常让任务卡在 in_progress**：finally 只释放 writer，
   不改状态，任务再也拾不到。
4. **单一写者令牌形同虚设**：先构造 ctx（writer 还是空串）后 acquire，
   于是并发检查永远不成立。

另含缓存命中率观测（判断 Prefix Caching 那一刀有没有效果的前提）。
"""
import pytest

from src.core.guard import BudgetGuard
from src.core.llm import _extract_cached_tokens
from src.core.tools import (AlreadySized, ToolContext, ToolError,
                            _is_external_ref, _split_hint, execute_tool,
                            normalize_rel)
from src.core.cache import ResultCache

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


def make_ctx(tmp_path, role="single"):
    return ToolContext(
        workspace=tmp_path / "ws", role=role,
        cache=ResultCache(tmp_path / ".agent_cache", max_dir_mb=10),
        sandbox_cfg={},
    )


# ==================== 1. 写权限不能被 .. 绕过 ====================

@pytest.mark.parametrize("evil", [
    "src/../tests/evil.py",
    "src/./../tests/evil.py",
    "src/sub/../../tests/evil.py",
])
def test_coder_cannot_escape_via_dotdot(tmp_path, evil):
    """Coder 可用任意项目目录，但 `..` 绕到 tests/ 必须被拒 —— 角色隔离的地基。"""
    ctx = make_ctx(tmp_path, "Coder")
    with pytest.raises(ToolError, match="不能写|无权写入"):
        execute_tool("write_file", {"path": evil, "content": "x"}, ctx)
    # 关键：不能真的落到 tests/
    assert not (tmp_path / "ws" / "tests" / "evil.py").exists()


def test_normalize_rel_folds_dotdot():
    assert normalize_rel("src/../tests/a.py") == "tests/a.py"
    assert normalize_rel("src/./a.py") == "src/a.py"


def test_normalize_rel_rejects_escape():
    for bad in ["../outside.py", "a/../../b.py", "/abs/path.py"]:
        with pytest.raises(ToolError):
            normalize_rel(bad)


def test_tester_cannot_write_src(tmp_path):
    """反向也要成立：Tester 不能写 src/。"""
    ctx = make_ctx(tmp_path, "Tester")
    with pytest.raises(ToolError, match="无权写入"):
        execute_tool("write_file", {"path": "src/../src/x.py", "content": "x"}, ctx)


# ==================== 2. Windows 反斜杠 ====================

def test_windows_backslash_is_accepted(tmp_path):
    """模型在 Windows 上写 `src\\main.py` 不该被误判无权写入。"""
    ctx = make_ctx(tmp_path, "Coder")
    out = execute_tool("write_file", {"path": "src\\main.py", "content": "x"}, ctx)
    assert "已写入" in out
    # 归一后必须是 src/main.py，不能出现反斜杠目录
    assert (tmp_path / "ws" / "src" / "main.py").is_file()


def test_split_hint_uses_posix():
    """拆分建议不能产出 `src\\snake/pages_part1.py` 这种混合分隔符。
    原实现用 Path.parent（保留反斜杠）拼正斜杠，Windows 上测试因此失败。"""
    hint = _split_hint("src\\snake\\pages.py")
    assert "\\" not in hint
    assert "src/snake/pages_part1.py" in hint


# ==================== 3. 外置回读不能死循环 ====================

def test_reading_external_file_returns_full_text(tmp_path):
    """回读 ext-*.txt 必须拿到全文，而不是又外置一次（被动结果的取回通道）。"""
    ctx = make_ctx(tmp_path)
    (tmp_path / "ws").mkdir(parents=True, exist_ok=True)
    # v1.8 起主动读不再外置，这里直接放一份系统外置的副本，专门测取回通道。
    payload = "line\n" * 1200
    (ctx.cache.dir / "ext-abc12345.txt").write_text(payload, encoding="utf-8")

    back = execute_tool("read_file", {"path": "ext-abc12345.txt"}, ctx)
    assert "结果已外置" not in back, "回读又被外置了 —— 死循环"
    assert back.count("line") == 1200, "拿到的不是全文"

    # 再读一次必须稳定，且不再产生新文件
    again = execute_tool("read_file", {"path": "ext-abc12345.txt"}, ctx)
    assert again == back
    assert len(list((tmp_path / ".agent_cache").glob("ext-*.txt"))) == 1


def test_external_ref_matches_bare_filename():
    """模型可能只截出文件名，不能因为不含目录就取不回。"""
    assert _is_external_ref("ext-abc12345.txt")
    assert _is_external_ref(".agent_cache/ext-abc12345.txt")
    assert _is_external_ref(".agent_cache\\ext-abc12345.txt")


def test_external_ref_rejects_other_files():
    """不是 ext- 开头的（哪怕在 cache 目录里）一律不认。"""
    assert not _is_external_ref(".agent_cache/secret.txt")
    assert not _is_external_ref("notes.txt")


def test_stale_external_ref_gives_clear_error(tmp_path):
    ctx = make_ctx(tmp_path)
    with pytest.raises(ToolError, match="外置文件已失效"):
        execute_tool("read_file", {"path": ".agent_cache/ext-gone.txt"}, ctx)


def test_already_sized_bypasses_externalize(tmp_path):
    """AlreadySized 标记必须让统一入口跳过外置。"""
    ctx = make_ctx(tmp_path)
    assert isinstance(AlreadySized("x"), str)     # 行为仍与字符串兼容
    (tmp_path / ".agent_cache").mkdir(exist_ok=True)
    (tmp_path / ".agent_cache" / "ext-abc.txt").write_text("y" * 5000,
                                                           encoding="utf-8")
    out = execute_tool("read_file", {"path": ".agent_cache/ext-abc.txt"}, ctx)
    assert "结果已外置" not in out
    assert "y" * 5000 in out  # CHG-27C: 首行版本锚点


# ==================== 4. 缓存命中率观测 ====================

def test_extract_cached_tokens_variants():
    assert _extract_cached_tokens({"prompt_tokens_details": {"cached_tokens": 500}}) == 500
    assert _extract_cached_tokens({"prompt_cache_hit_tokens": 300}) == 300
    assert _extract_cached_tokens({}) == 0          # 没有就记 0，不猜
    assert _extract_cached_tokens({"prompt_tokens_details": {}}) == 0


def test_cache_hit_ratio():
    guard = BudgetGuard(per_task_tokens=100000)
    guard.consume_tokens(1000, prompt_tokens=800, completion_tokens=200,
                         cached_tokens=600)
    assert guard.cached_tokens == 600
    assert abs(guard.cache_hit_ratio - 0.75) < 1e-6


def test_cache_hit_ratio_zero_when_no_prompt():
    """没有输入时给 0.0，不要除零也不要猜。"""
    assert BudgetGuard(per_task_tokens=1000).cache_hit_ratio == 0.0


def test_report_shows_hit_ratio():
    guard = BudgetGuard(per_task_tokens=100000)
    guard.consume_tokens(1000, prompt_tokens=800, completion_tokens=200,
                         cached_tokens=640)
    assert "缓存命中 80%" in guard.report()


def test_reset_task_clears_cached():
    guard = BudgetGuard(per_task_tokens=100000)
    guard.consume_tokens(1000, prompt_tokens=800, completion_tokens=200,
                         cached_tokens=600)
    guard.reset_task()
    assert guard.cached_tokens == 0


# ==================== 5. 异常兜底与写者令牌 ====================

def _build_loop(tmp_path):
    import json
    from src.core import config as cfgmod
    from src.harness.loop import RalphLoop

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_unexpected_exception_does_not_stick_in_progress(tmp_path, monkeypatch):
    """未预期异常必须把任务转到 blocked，而不是永远卡在 in_progress。

    原来只捕获 BudgetExceeded / LLMError，OSError 之类会直接冒泡，
    而 finally 只释放 writer、不改状态 —— 任务再也拾不到（实测确认）。
    """
    from src.harness.loop import RalphLoop
    from src.harness.tasks import Task

    loop = _build_loop(tmp_path)
    task = Task("T-1", "x", status="in_progress",
                acceptance={"commands": ["true"], "assert_points": []})
    loop.tasks.add(task)

    def boom(*a, **kw):
        raise OSError("磁盘满")

    monkeypatch.setattr(RalphLoop, "_run_one_round", boom)

    result = loop._execute_task(task)
    assert not result.ok
    after = loop.tasks.get("T-1")
    assert after.status == "blocked", f"任务卡在 {after.status}，再也拾不到"
    assert after.last_error, "未记录 last_error"
    assert after.can_resume, "异常属于环境问题，应当可续跑"


def test_writer_token_is_set_before_tools_run(tmp_path, monkeypatch):
    """ctx.writer 必须在构造工具上下文时就是真实持有者。

    原实现先构造 ctx（self.writer 还是空串）后 acquire，
    于是 tools 里的并发写检查 `ctx.writer != ctx.role` 永远不成立 ——
    单一写者令牌形同虚设。
    """
    from src.harness.loop import RalphLoop
    from src.harness.tasks import Task

    loop = _build_loop(tmp_path)
    task = Task("T-1", "x", status="in_progress", assignee="Coder",
                acceptance={"commands": ["true"], "assert_points": []})
    loop.tasks.add(task)

    captured = {}

    def fake_round(self, t, ctx):
        captured["writer"] = ctx.writer
        return "done", True

    monkeypatch.setattr(RalphLoop, "_run_one_round", fake_round)
    loop._execute_task(task)

    assert captured.get("writer") == "Coder", (
        f"ctx.writer 是 {captured.get('writer')!r}，并发写检查永远不会触发")
