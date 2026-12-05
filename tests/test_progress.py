"""过程展示：既不刷屏，也不该静默。

要守住的边界：
- 每一步工具调用都要可见（否则用户分不清"在跑"和"卡住了"）；
- 长文本必须截断（否则一个 read_file 就能刷满几屏）；
- 展示器自己出错不能把任务搞挂（可视化是锦上添花）；
- 关掉之后确实什么都不输出。
"""
import json


from src.core import config as cfgmod
from src.core.llm import ChatResult
from src.harness.loop import RalphLoop
from src.harness.tasks import Task
from src.ui.progress import ProgressRenderer, args_brief, brief


def build_loop(tmp_path, progress=None):
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test",
                     prompt_path=tmp_path / "prompt.md", progress=progress)


def acceptance():
    return {"commands": ["python -m pytest tests/ -q"], "assert_points": ["x"]}


# ==================== 1. 摘要函数 ====================

def test_brief_truncates_long_text():
    assert len(brief("x" * 500, 90)) <= 95
    assert brief("x" * 500, 90).endswith("…")


def test_brief_collapses_newlines():
    assert "\n" not in brief("第一行\n第二行\r\n第三行")


def test_args_brief_prefers_informative_keys():
    text = args_brief({"path": "src/a.py", "content": "x" * 200, "other": "z"})
    assert "path=src/a.py" in text
    assert len(text) < 150, "参数摘要不该把长内容全打出来"


def test_args_brief_handles_empty():
    assert args_brief({}) == ""
    assert args_brief(None) == ""


# ==================== 2. 渲染器输出 ====================

def test_steps_are_visible(capsys):
    """每一步都要有输出 —— 这是过程展示存在的全部理由。"""
    p = ProgressRenderer()
    p.start("T-1", "写个计算器", "Coder")
    p.tool_call("write_file", {"path": "src/calc.py", "content": "x" * 100})
    p.tool_result("write_file", "已写入 src/calc.py（100 字符）", 12)
    p.verify("python -m pytest tests/ -q")
    p.verify_done(True, "12 passed")
    p.end(True, "完成", 36464, 0.073, 42.0)

    out = capsys.readouterr().out
    assert "write_file" in out
    assert "src/calc.py" in out
    assert "验收" in out
    assert "完成" in out


def test_quiet_renders_nothing(capsys):
    """关掉之后确实什么都不输出 —— 批处理场景不该被刷屏。"""
    p = ProgressRenderer(verbose=False)
    p.start("T-1", "x")
    p.tool_call("read_file", {"path": "a"})
    p.end(True, "ok")
    assert capsys.readouterr().out == ""


def test_review_progress_is_shown(capsys):
    p = ProgressRenderer()
    p.review(2, 5)
    p.review_done(False, "partial", 3)
    out = capsys.readouterr().out
    assert "2/5" in out
    assert "不放行" in out
    assert "partial" in out


# ==================== 3. 集成：loop 真的会调用展示器 ====================

def test_loop_emits_tool_events(tmp_path, monkeypatch):
    """跑一轮，确认工具调用与结果都被展示出来。"""
    events: list[str] = []

    class Recorder(ProgressRenderer):
        """记录事件名，不打印（verbose=False 免得刷屏）。

        注意要显式覆盖方法：__getattr__ 只在属性"找不到"时触发，
        而这些方法父类都有，靠 __getattr__ 根本拦不到 —— 这个坑
        第一版就踩了，表现为事件一个都没记到。
        """
        def __init__(self):
            super().__init__(verbose=False)

        def start(self, *a, **kw):
            events.append("start")

        def thinking(self, *a, **kw):
            events.append("thinking")

        def tool_call(self, *a, **kw):
            events.append("tool_call")

        def tool_result(self, *a, **kw):
            events.append("tool_result")

        def verify(self, *a, **kw):
            events.append("verify")

        def verify_done(self, *a, **kw):
            events.append("verify_done")

        def end(self, *a, **kw):
            events.append("end")

    loop = build_loop(tmp_path, progress=Recorder())
    loop.tasks.add(Task("T-1", "写个函数", acceptance=acceptance()))
    loop._verify = lambda task, workspace=None: (True, "ok")

    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="开始", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c1", "name": "write_file",
                                             "arguments": json.dumps(
                                                 {"path": "src/a.py", "content": "x"})},
                                            {"id": "c2", "name": "finish",
                                             "arguments": '{"summary": "done"}'}]))

    loop.run_next()
    assert "start" in events
    assert "tool_call" in events
    assert "tool_result" in events
    assert "end" in events


def test_loop_works_without_progress(tmp_path, monkeypatch):
    """不传展示器时一切照旧 —— 测试与脚本调用都依赖这一点。"""
    loop = build_loop(tmp_path, progress=None)
    loop.tasks.add(Task("T-1", "x", acceptance=acceptance()))
    loop._verify = lambda task, workspace=None: (True, "ok")
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c1", "name": "finish",
                                             "arguments": '{"summary": "ok"}'}]))
    result = loop.run_next()
    assert result.ok is True


def test_broken_renderer_does_not_break_task(tmp_path, monkeypatch):
    """展示器抛异常不能把任务搞挂 —— 可视化是锦上添花。"""

    class Broken:
        def __getattr__(self, name):
            def _boom(*a, **kw):
                raise RuntimeError("渲染器炸了")
            return _boom

    loop = build_loop(tmp_path, progress=Broken())
    loop.tasks.add(Task("T-1", "x", acceptance=acceptance()))
    loop._verify = lambda task, workspace=None: (True, "ok")
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c1", "name": "finish",
                                             "arguments": '{"summary": "ok"}'}]))
    assert loop.run_next().ok is True


# ==================== 4. 预算可见 ====================

def test_budget_line_shows_cost(capsys):
    ProgressRenderer().budget(36464, 500000, 0.073, "预算已用 80%")
    out = capsys.readouterr().out
    assert "36464" in out
    assert "0.073" in out
    assert "80%" in out
