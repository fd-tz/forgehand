"""编辑器层（v1.9/v1.10）：软止损自证、补全、修复建议、面板布局。"""
import json

import pytest

from src.core import config as cfgmod
from src.core import holes
from src.core.llm import ChatResult
from src.harness import webui
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def make_ctx(tmp_path):
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True, exist_ok=True)
    return type("Ctx", (), {"role": "single", "workspace": ws,
                            "allowed_write_paths": ["src/"],
                            "last_meta": {}, "cache": None})()


def test_soft_stop_injects_evidence_then_requires_proof(tmp_path):
    loop = build_loop(tmp_path)
    task = Task("T-1", "改 src/calcx/page.py", acceptance={"commands": []})
    loop._current_task = task
    ctx = make_ctx(tmp_path)
    loop._begin_round(task, ctx)

    # 交替 READ / VERIFY：每次换挡成新组，12 组后触发 stalled（无有效写入）
    for index in range(12 * 2):
        name = "read_file" if index % 2 == 0 else "run_tests"
        ctx.last_meta = {"tool": name, "kind": "READ" if name == "read_file" else "VERIFY"}
        loop._record_activity(name, {"path": "src/a.py"}, "ok", ctx)

    # CHG-27：注入被推迟到 tool 消息之后；先确认挂起，再 flush。
    assert loop._pending_soft_ctx is not None
    loop.history.append({"role": "tool", "tool_call_id": "c1", "content": "ok"})
    loop._flush_soft_stop()
    assert loop._soft_stop_used is True
    assert loop._awaiting_proof is True
    assert "软止损" in loop.history[-1]["content"]
    roles = [m["role"] for m in loop.history]
    assert roles[-2] == "tool" and roles[-1] == "user"

    with pytest.raises(Exception) as exc:
        loop._consume_self_proof({})
    assert "self_proof_failed" in str(exc.value)


def test_valid_self_proof_is_recorded(tmp_path):
    loop = build_loop(tmp_path)
    task = Task("T-1", "x", acceptance={"commands": []})
    loop._current_task = task
    ctx = make_ctx(tmp_path)
    loop._begin_round(task, ctx)
    loop._awaiting_proof = True
    loop._consume_self_proof({"intent": {
        "target_file": "src/calcx/page.py",
        "change": "把 game_over 的返回值改成 True",
        "evidence": "tests/test_page.py:42 expected True actual False",
    }})
    assert loop._awaiting_proof is False
    assert loop._round_proof["target_file"] == "src/calcx/page.py"


def test_self_proof_rejects_probe_file(tmp_path):
    loop = build_loop(tmp_path)
    loop._awaiting_proof = True
    with pytest.raises(Exception):
        loop._consume_self_proof({"intent": {
            "target_file": "src/_selfcheck_page.py",
            "change": "写一段自检脚本看看状态",
            "evidence": "FAILED",
        }})


def test_probe_files_do_not_count_as_effective(tmp_path):
    from src.harness.round_support import _is_probe_path

    assert _is_probe_path("src/_selfcheck_page.py")
    assert _is_probe_path("tests/tmp_probe.py")
    assert not _is_probe_path("src/calcx/page.py")


# ---------------- 补全 / 修复建议接口 ----------------

def make_server(tmp_path, completion=True):
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / ".harness").mkdir(parents=True, exist_ok=True)
    cfg = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    cfg["holes"]["INLINE_COMPLETION"] = completion
    return webui.UIServer(tmp_path, cfg, project=project, port=0)


def test_complete_returns_insert_text(monkeypatch, tmp_path):
    server = make_server(tmp_path)
    monkeypatch.setattr(cfgmod, "get_api_key", lambda *a, **k: "sk-test")
    seen = {}

    def fake_chat(*args, **kwargs):
        seen["max_tokens"] = kwargs.get("max_tokens")
        return ChatResult(content="    return True", prompt_tokens=10,
                          completion_tokens=4, total_tokens=14, model="t")

    monkeypatch.setattr("src.core.llm.chat", fake_chat)
    out = server.complete("def f():\n", "", "src/a.py")
    assert out["text"].strip() == "return True"
    assert seen["max_tokens"] == 96          # 补全必须短


def test_complete_respects_hole_switch(monkeypatch, tmp_path):
    server = make_server(tmp_path, completion=False)
    monkeypatch.setattr(cfgmod, "get_api_key", lambda *a, **k: "sk-test")
    with pytest.raises(ValueError, match="补全"):
        server.complete("x = 1\n")


def test_assist_fix_returns_text(monkeypatch, tmp_path):
    server = make_server(tmp_path)
    monkeypatch.setattr(cfgmod, "get_api_key", lambda *a, **k: "sk-test")
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda *a, **k: ChatResult(content="原因：条件写反\n```python\nreturn True\n```",
                                   prompt_tokens=5, completion_tokens=5,
                                   total_tokens=10, model="t"))
    out = server.assist("fix", "return False", "src/a.py", "第 3 行")
    assert "return True" in out["text"]


def test_assist_without_key_reports_clearly(monkeypatch, tmp_path):
    server = make_server(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("no key")

    monkeypatch.setattr(cfgmod, "get_api_key", boom)
    with pytest.raises(ValueError, match="API Key"):
        server.assist("explain", "x = 1")


# ---------------- 面板 / 页面锚点 ----------------

def test_page_has_resizable_panels_and_editor():
    from src.harness.webui_page import PAGE

    for anchor in ("dragSide", "dragBottom", "toggleFocus", "toggleSide",
                   "toggleLogs", "cmHost", "CodeMirror", "cm-occ",
                   "assist('fix')", "onEditorChange", "welcome",
                   "/static/codemirror/codemirror.min.js"):
        assert anchor in PAGE, f"页面缺少 {anchor}"
    assert "<textarea id=\"editor\"" not in PAGE      # 编辑器已换成 CodeMirror
    assert "tab-size" in PAGE


def test_editor_has_occurrence_highlighting():
    from src.harness.webui_page import PAGE

    # 光标旁的词要在全文件里高亮：getSearchCursor + markText + cm-occ
    assert "getSearchCursor" in PAGE and "markText" in PAGE
    assert "cm-occ" in PAGE
    assert "highlightOccurrences" in PAGE


def test_editor_shortcuts_and_dock():
    from src.harness.webui_page import PAGE

    for key in ("'Ctrl-Z'", "'Ctrl-Y'", "'Ctrl-F'", "'Ctrl-G'", "'Ctrl-D'",
                "'Ctrl-/'"):
        assert key in PAGE, key
    # 解释输出走右侧面板，不再用浮层挡代码
    assert "aiDock" in PAGE and "renderAi" in PAGE
    assert "runCode('file')" in PAGE and "runCode('tests')" in PAGE


def test_run_file_executes_in_project(tmp_path):
    from src.harness import runner

    project = tmp_path / "proj"
    project.mkdir()
    (project / "hello.py").write_text("print('hi from forgehand')", encoding="utf-8")
    result = runner.run_file(project, "hello.py", timeout=20)
    assert result["ok"] is True
    assert "hi from forgehand" in result["stdout"]
    assert result["code"] == 0


def test_run_file_rejects_outside_project(tmp_path):
    from src.harness import runner

    project = tmp_path / "proj"
    project.mkdir()
    with pytest.raises(ValueError):
        runner.run_file(project, "../evil.py")


def test_completion_engine_is_syntax_aware():
    """补全按语法上下文：变量、导入模块、库成员，字符串/注释不补。"""
    from src.harness.webui_page import PAGE

    for anchor in ("STDLIB_MODULES", "MODULE_ATTRS", "TYPE_ATTRS",
                   "resolveAttributes", "getSyntax", "localNames",
                   "docImports", "prevChar"):
        assert anchor in PAGE, anchor
    assert "string|comment" in PAGE          # 字符串/注释里直接返回空
    assert "不知道对象类型就不补" in PAGE      # 不猜成员


def test_editor_run_uses_dedicated_route():
    """编辑器「运行」不能和任务运行共用 /api/run（会被先注册的路由吃掉）。"""
    from src.harness.webui import UIServer
    from src.harness.webui_page import PAGE

    import inspect

    source = inspect.getsource(UIServer.handler)
    assert '"/api/exec"' in source and '"/api/run"' in source
    assert "post('/api/exec'" in PAGE          # 编辑器运行
    assert "post('/api/run'" in PAGE           # 任务运行


def test_workspace_relative_to_app_root(tmp_path, monkeypatch):
    """相对 workspace 按应用根解析，不受启动时 cwd 影响（双击的 cwd 可能别处）。"""
    cfg = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    cfg["workspace"] = "./.worktrees/task-001"
    (tmp_path / ".harness").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("FORGEHAND_WORKSPACE_DIR", str(tmp_path / "safe"))
    server = webui.UIServer(tmp_path, cfg, project=None, port=0)
    assert server.project == (tmp_path / "safe").resolve()


def test_run_code_endpoint_uses_safe_path(tmp_path):
    from src.harness import runner

    server = make_server(tmp_path)
    with pytest.raises(ValueError):
        runner.run_route(server.project, "../config.json")


def test_static_files_served_and_traversal_blocked(tmp_path):
    server = make_server(tmp_path)
    body, content_type = server.static_file("codemirror/codemirror.min.js")
    assert content_type == "application/javascript"
    assert b"CodeMirror" in body and len(body) > 100_000
    with pytest.raises(ValueError):
        server.static_file("../config.json")
    with pytest.raises(ValueError):
        server.static_file("codemirror/../../secret.py")
    with pytest.raises(ValueError):
        server.static_file("codemirror/codemirror.min.css.bak")


def test_codemirror_vendor_is_bundled():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    vendor = root / "src" / "ui" / "vendor" / "codemirror"
    for name in ("codemirror.min.js", "codemirror.min.css",
                 "mode/python/python.min.js", "addon/edit/matchbrackets.min.js"):
        path = vendor / name
        assert path.is_file() and path.stat().st_size > 1000, name


def test_welcome_closed_by_window_counts_as_seen():
    """直接关窗口也算看过：pagehide 时上报，不依赖 localStorage。"""
    from src.harness.webui_page import PAGE

    assert "pagehide" in PAGE and "beforeunload" in PAGE
    assert "sendBeacon('/api/welcome')" in PAGE
    assert "keepalive:true" in PAGE and "welcomeReported" in PAGE
    assert "forgehand-welcome" not in PAGE


def test_welcome_guide_is_first_run_only():
    from src.harness.webui_page import PAGE

    assert "把一句话" in PAGE
    assert "welcome_seen" in PAGE
    assert "forgehand-welcome" not in PAGE


def test_completion_is_local_by_default():
    """补全走本地词表/关键字，不调用模型；接口仍可用但默认关闭。"""
    from src.harness.webui_page import PAGE

    assert holes.HOLES[holes.INLINE_COMPLETION].enabled is False
    assert cfgmod.DEFAULT_CONFIG["holes"].get("INLINE_COMPLETION") is False
    assert "'/api/complete'" not in PAGE       # 页面不再请求模型补全
    for anchor in ("compList", "candidates", "openCompletion", "acceptComp",
                   "compPrefix"):
        assert anchor in PAGE, anchor
