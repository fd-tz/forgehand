"""第二批成本优化回归（示例文件的"低风险快速项"）。

1. `tool_choice="required"`：模型除 finish 外必须给工具调用，
   不再输出"我先看看…"这类按输出价计费却无用的文字。
2. 重试 10 → 4 + 总退避封顶：服务端稳定，10 次退避累加要几分钟。
3. Reviewer 分片上限可配（原为常量 12，96K 字符 + 12 次模型调用）；
   总量封顶后 coverage 自然变 partial，从而**不放行**。
4. 验收命令用 shlex（支持引号）+ lint 类先跑（ruff 1 秒 vs pytest 几十秒）。
"""
import pytest

from src.core import netcheck
from src.harness import verify as verifymod


pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


# ==================== 1. tool_choice ====================

def test_tool_choice_defaults_to_auto(monkeypatch):
    """默认必须是 auto。

    实测 deepseek-flash 处于思考模式，tool_choice="required" 会直接 HTTP 400
    （"Thinking mode does not support this tool_choice"），
    而单测是 mock 的，只有真实请求才暴露得出来。
    """
    import json as _json
    import src.core.llm as llm

    captured = {}

    class FakeResp:
        def read(self):
            return _json.dumps({"choices": [{"message": {"content": "ok"}}],
                                "usage": {"total_tokens": 5}}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(llm.urllib.request, "urlopen",
                        lambda req, timeout=None: (captured.update(
                            _json.loads(req.data.decode())), FakeResp())[1])
    llm.chat([{"role": "user", "content": "hi"}], "sk",
             tools=[{"type": "function", "function": {"name": "finish"}}])
    assert captured["tool_choice"] == "auto"


def test_tool_choice_absent_without_tools(monkeypatch):
    """没给工具时不能设 required —— 那会让模型无法回答。"""
    import json as _json
    import src.core.llm as llm

    captured = {}

    class FakeResp:
        def read(self):
            return _json.dumps({"choices": [{"message": {"content": "ok"}}],
                                "usage": {"total_tokens": 5}}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(llm.urllib.request, "urlopen",
                        lambda req, timeout=None: (captured.update(
                            _json.loads(req.data.decode())), FakeResp())[1])
    llm.chat([{"role": "user", "content": "hi"}], "sk")
    assert "tool_choice" not in captured


# ==================== 2. 重试与退避 ====================

def test_max_retries_is_four():
    """10 → 4：真出错时 10 次退避累加几分钟，用户只看到"一直在转"。"""
    assert netcheck.MAX_RETRIES == 4


def test_total_backoff_caps_total_wait(monkeypatch):
    """总退避封顶：宁可早点失败，也不要让用户干等几分钟。"""
    import src.core.llm as llm

    sleeps = []
    monkeypatch.setattr(llm.time, "sleep", lambda s: sleeps.append(s))

    import io
    import urllib.error
    import urllib.request

    def boom(req, timeout=None):
        raise urllib.error.HTTPError("u", 500, "Server Error", {},
                                     io.BytesIO(b'{"error":{"message":"x"}}'))

    monkeypatch.setattr(urllib.request, "urlopen", boom)

    with pytest.raises(llm.LLMError):
        llm.chat([{"role": "user", "content": "hi"}], "sk",
                 max_retries=10, max_total_backoff=1.0)

    assert sum(sleeps) <= 1.0 + 0.01, f"退避总时长 {sum(sleeps)}s 未封顶"


# ==================== 3. Reviewer 上限 ====================

def test_review_max_chunks_is_configurable():
    """分片上限改为可配置：常量 12 意味着 96K 字符 + 12 次模型调用。"""
    from src.core.config import DEFAULT_CONFIG
    assert "review" in DEFAULT_CONFIG
    assert DEFAULT_CONFIG["review"]["max_chunks"] <= 6
    assert DEFAULT_CONFIG["review"]["max_total_chars"] > 0


def test_review_truncation_never_approves(monkeypatch):
    """超出总量的 diff 必须 partial 且不放行。

    原测试只是在测试里重算了一遍切片，没有走 _run_review，
    所以没发现"先截断再分片 → chunks_total 只算截断后 → coverage=full
    → 假放行"这条路径。
    """
    from pathlib import Path
    from types import SimpleNamespace

    from src.core import review as review_mod
    from src.harness.orchestrator import OrchestratorMixin

    class Probe(OrchestratorMixin):
        def __init__(self):
            self.root = Path(".")
            self.cfg = {"review": {"max_chunk_chars": 100, "max_chunks": 2,
                                   "max_total_chars": 250}}
            self.last_review = None
            self.logger = SimpleNamespace(info=lambda *a, **k: None,
                                          warn=lambda *a, **k: None)

        def _emit(self, *a, **k):
            pass

        def _review_chunk(self, task, chunk, index, total):
            return review_mod.ReviewResult(
                verdict="approved", coverage="full", summary="ok",
                chunks_total=total, chunks_reviewed=1)

    monkeypatch.setattr(review_mod, "collect_diff",
                        lambda ws, root=None: "diff --git a/x\n+" + "x" * 1000)
    probe = Probe()
    ok, _ = probe._run_review(SimpleNamespace(id="T", title="t"), Path("."), "")
    assert ok is False, "只审了前 250/1000 字符却放行了"
    assert probe.last_review.coverage == "partial"


# ==================== 4. 验收命令 ====================

def test_order_puts_lint_first():
    """ruff 1 秒 vs pytest 几十秒：快的先跑，别等白跑完才知道。"""
    cmds = ["python -m pytest tests/ -q",
            "python -m ruff check src/ --select F401"]
    out = verifymod.order(cmds)
    assert "ruff" in out[0]
    assert "pytest" in out[-1]
    assert len(out) == 2


def test_order_is_stable():
    """只把 lint 类提前，其余相对顺序不变。"""
    cmds = ["a", "b ruff", "c", "d mypy"]
    out = verifymod.order(cmds)
    assert out.index("a") < out.index("c")
    assert out[0] == "b ruff" and out[1] == "d mypy"


def test_argv_supports_quoted_args():
    """shlex 而不是 split：-k "not slow" 必须是一个参数。"""
    argv = verifymod.argv('python -m pytest -k "not slow"')
    assert "not slow" in argv
    assert argv[-1] == "not slow"


def test_split_env_extracts_posix_prefix():
    """`VAR=x cmd` 是环境变量前缀，不能把 VAR=x 当可执行文件。"""
    env, args = verifymod.split_env('SDL_VIDEODRIVER=dummy python -c "print(1)"')
    assert env == {"SDL_VIDEODRIVER": "dummy"}
    assert args == ["python", "-c", "print(1)"]
    # argv 是 split_env 的兼容入口，也必须剥掉前缀
    assert verifymod.argv('SDL_VIDEODRIVER=dummy python -c "print(1)"') == args


def test_split_env_only_strips_leading_assignments():
    """命令中间出现的 KEY=VALUE 是普通参数，不能被当成环境变量吃掉。"""
    env, args = verifymod.split_env("python -c pass KEY=VALUE")
    assert env == {}
    assert args[-1] == "KEY=VALUE"


def test_speed_up_does_not_disable_cacheprovider():
    """--lf 由 cacheprovider 提供；禁用插件后 pytest 会报 unrecognized arguments。"""
    cmd = verifymod.speed_up_pytest("python -m pytest tests/ -q")
    assert "--lf" not in cmd
    assert "no:cacheprovider" not in cmd


def test_argv_keeps_windows_paths():
    """Windows 上 posix=False，否则反斜杠会被当成转义吃掉。"""
    import os
    if os.name == "nt":
        argv = verifymod.argv(r"pytest tests\unit\test_a.py")
        assert any("test_a.py" in a for a in argv)
    else:
        argv = verifymod.argv("pytest tests/unit/test_a.py")
        assert "tests/unit/test_a.py" in argv
