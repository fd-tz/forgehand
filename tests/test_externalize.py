"""工具结果外置测试。

要防的事：长工具结果（读大文件、跑测试、抓网页）直接进 history，
几轮之后上下文就被撑爆，而模型完全不知道自己看到的是截断的还是全的。
"""

from src.core.cache import ResultCache
from src.core.tools import ToolContext, _externalize, execute_tool

LONG = 5000


def make_ctx(tmp_path, threshold=2000):
    cache = ResultCache(tmp_path / ".agent_cache")
    return ToolContext(workspace=tmp_path, role="single", cache=cache,
                       audit_path=tmp_path / "audit.jsonl",
                       externalize_threshold=threshold)


def long_text(size=LONG) -> str:
    """可区分的长文本：每行带序号，便于断言"后半段没进历史"。

    不能用 "x" * 5000 —— 全文每个字符都一样，摘要碰巧也全是 x，
    断言"原文没混进历史"会假通过（或假失败），测不出真东西。
    """
    return "\n".join(f"line {i:04d} payload" for i in range(size // 20))


def register_long_tool(monkeypatch, size=LONG):
    """注册一个返回超长文本的工具，模拟"读了个大文件"。"""
    import src.core.tools as tools

    def fake(ctx, args):
        return long_text(size)

    monkeypatch.setitem(tools.REGISTRY, "big_tool", fake)


def test_long_result_is_externalized(tmp_path):
    """超阈值结果落盘，返回的不是全文。"""
    ctx = make_ctx(tmp_path)
    text = "y" * LONG
    out = _externalize(ctx, text)
    assert len(out) < 500, f"外置后仍然很长: {len(out)}"
    assert "已外置" in out
    assert str(LONG) in out          # 要说明原文本有多长


def test_full_text_written_to_cache(tmp_path):
    """完整原文必须真的落盘，否则"见 xxx"是句空话。"""
    ctx = make_ctx(tmp_path)
    text = "z" * LONG
    out = _externalize(ctx, text)

    path = next(p for p in (tmp_path / ".agent_cache").glob("ext-*.txt"))
    assert path.read_text(encoding="utf-8") == text
    assert str(path) in out


def test_short_result_untouched(tmp_path):
    """短结果不能被无谓地外置 —— 那会多一堆文件还没好处。"""
    ctx = make_ctx(tmp_path)
    text = "很短的结果"
    assert _externalize(ctx, text) == text
    assert not list((tmp_path / ".agent_cache").glob("ext-*.txt"))


def test_execute_tool_externalizes_every_tool(tmp_path, monkeypatch):
    """外置必须发生在统一入口，而不是各工具自己记得调用 ——
    分散写一定会漏，漏掉的那个就是撑爆上下文的那个。"""
    register_long_tool(monkeypatch)
    ctx = make_ctx(tmp_path)
    out = execute_tool("big_tool", {}, ctx)
    assert len(out) < 500
    assert "已外置" in out


def test_history_gets_summary_not_full_text(tmp_path, monkeypatch):
    """本任务卡的核心断言：history 里只有摘要 + 路径，不是 5000 字原文。"""
    import json
    from src.core.config import DEFAULT_CONFIG
    from src.harness.loop import RalphLoop

    register_long_tool(monkeypatch)
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    conf = json.loads(json.dumps(DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    loop = RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")

    ctx = make_ctx(tmp_path)
    output = loop._exec_and_record("big_tool", {}, ctx)
    loop.history.append({"role": "user", "content": f"[工具 big_tool 返回]\n{output}"})

    in_history = loop.history[-1]["content"]
    # 上限按 400 而不是 300：路径本身长度可变（目录名带空格/中文时更长），
    # 300 会把"外置生效"误判成失败。
    assert len(in_history) < 400, f"history 里有 {len(in_history)} 字，外置没生效"
    assert "line 0200" not in in_history          # 后半段原文没混进历史
    assert ".agent_cache" in in_history          # 给了可取回的路径

    # 完整文件确实存在且内容完整
    cache_dir = tmp_path / ".agent_cache"
    saved = list(cache_dir.glob("ext-*.txt"))
    assert saved, "外置文件不存在"
    full = saved[0].read_text(encoding="utf-8")
    assert "line 0200" in full                   # 全文在外置文件里
    assert len(full) == len(long_text())   # 完整，没有丢内容


def test_no_cache_dir_falls_back_to_truncation(tmp_path):
    """没有缓存目录时也不能把长文本塞进历史 —— 截断比撑爆好。"""
    ctx = ToolContext(workspace=tmp_path, role="single", cache=None,
                      audit_path=tmp_path / "audit.jsonl",
                      externalize_threshold=2000)
    out = _externalize(ctx, "w" * LONG)
    assert len(out) < 2100
    assert "截断" in out


def test_externalize_failure_degrades_instead_of_crashing(tmp_path, monkeypatch):
    """落盘失败（磁盘满/权限）不能让工具调用整个失败。"""
    ctx = make_ctx(tmp_path)
    monkeypatch.setattr(ctx.cache, "externalize",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("磁盘已满")))
    out = _externalize(ctx, "v" * LONG)
    assert len(out) < 2200
    assert "截断" in out


def test_audit_records_original_size(tmp_path, monkeypatch):
    """审计记的是外置前的原始长度 —— 排障时要知道结果本来有多大。

    注意：审计不存全文（那是外置文件的事），但长度必须是原始的 5000，
    不能记成外置后的 200 多，否则无法判断上下文压力来自哪里。
    """
    import json as _json

    register_long_tool(monkeypatch)
    ctx = make_ctx(tmp_path)
    execute_tool("big_tool", {}, ctx)
    entry = _json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8").strip())
    assert entry["result_chars"] == len(long_text())


# ==================== 主动读 vs 被动结果 ====================
# v1.8 §4 改了口径：主动点名要读的源文件直接给全文（或按行范围给），
# 不再绕 ext 两跳；只有**被动结果**才外置 —— 否则 read_file 只回一句
# "已外置"，再读 ext 才拿到全文，两步都进不了按内容哈希的判重。

def test_read_file_under_limit_is_inline(tmp_path):
    """5000 字的文件直接给全文，不落 ext。"""
    ctx = make_ctx(tmp_path)
    (tmp_path / "big.py").write_text(long_text(5000), encoding="utf-8")

    out = execute_tool("read_file", {"path": "big.py"}, ctx)
    assert "已外置" not in out
    assert len(out) > 3000
    assert not list((tmp_path / ".agent_cache").glob("ext-*.txt"))


def test_read_file_over_limit_is_chunked(tmp_path):
    """超过主动读上限才切块：返回块清单 + 第一块，不落 ext。"""
    ctx = make_ctx(tmp_path)
    (tmp_path / "huge.py").write_text(long_text(30000), encoding="utf-8")

    out = execute_tool("read_file", {"path": "huge.py"}, ctx)
    assert "切块" in out and "read_chunks" in out
    assert "已外置" not in out
    assert not list((tmp_path / ".agent_cache").glob("ext-*.txt"))


def test_read_file_history_stays_short(tmp_path):
    """超大文件切块后，history 里只有块清单 + 第一块，不是全文。"""
    import json
    from src.core.config import DEFAULT_CONFIG
    from src.harness.loop import RalphLoop

    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    conf = json.loads(json.dumps(DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    loop = RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")

    ctx = make_ctx(tmp_path)
    (tmp_path / "big.py").write_text(long_text(30000), encoding="utf-8")
    output = loop._exec_and_record("read_file", {"path": "big.py"}, ctx)
    loop.history.append({"role": "user", "content": f"[工具 read_file 返回]\n{output}"})

    in_history = loop.history[-1]["content"]
    assert len(in_history) < 20000, f"history 里有 {len(in_history)} 字"
    assert "chk-" in in_history
    assert "line 0390" not in in_history     # 后面的块没有一次性灌进来


def test_run_tests_long_output_is_externalized(tmp_path, monkeypatch):
    """测试输出动辄几千行 —— 不压进历史是上下文爆炸的头号来源。"""
    from src.core import sandbox

    class FakeResult:
        returncode = 1
        stdout = long_text(5000)
        stderr = ""
        timeout = False

    monkeypatch.setattr(sandbox, "run_command", lambda *a, **k: FakeResult())
    ctx = make_ctx(tmp_path)
    out = execute_tool("run_tests", {}, ctx)
    # _shrink_test_output 会先压缩，这里只要保证没把长文本整段带出来
    assert len(out) < 2000, f"run_tests 返回了 {len(out)} 字"


def test_short_read_not_externalized(tmp_path):
    """小文件不该被无谓外置 —— 多一堆文件还没好处。"""
    ctx = make_ctx(tmp_path)
    (tmp_path / "small.py").write_text("x = 1\n", encoding="utf-8")
    out = execute_tool("read_file", {"path": "small.py"}, ctx)
    assert "x = 1" in out  # CHG-27C: 首行版本锚点
    assert not list((tmp_path / ".agent_cache").glob("ext-*.txt"))
