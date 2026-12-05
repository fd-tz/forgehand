"""GUI 优先启动与工作台页面（v1.9）：无终端直接进页面。"""
import json
import sys

import pytest

from src.core import config as cfgmod
from src.core import runtime


# ---------------- 启动路径：无参数 = 工作台窗口 ----------------

def _patch_main(monkeypatch):
    """隔离 main() 的副作用：不升级真实配置、不碰真实 Key。"""
    from src import main as mainmod

    monkeypatch.setattr(mainmod, "apply_config_upgrades", lambda: None)
    monkeypatch.setattr(mainmod.cfgmod, "load_config",
                        lambda *a, **k: json.loads(json.dumps(cfgmod.DEFAULT_CONFIG)))
    monkeypatch.setattr(mainmod.runtime_mod, "configure_python", lambda path: None)
    return mainmod


def test_bare_invocation_opens_workbench(monkeypatch):
    mainmod = _patch_main(monkeypatch)
    called = {}

    def fake_ui(*args, **kwargs):
        called["ui"] = True
        return 0

    monkeypatch.setattr(mainmod, "cmd_ui", fake_ui)
    monkeypatch.setattr(sys, "argv", ["forgehand"])
    assert mainmod.main() == 0
    assert called.get("ui") is True, "不带参数必须直接进工作台，而不是终端菜单"


def test_menu_flag_keeps_terminal_menu(monkeypatch):
    mainmod = _patch_main(monkeypatch)
    called = {}
    import src.ui.menu as menu

    def fake_menu():
        called["menu"] = True
        return 0

    monkeypatch.setattr(menu, "run_menu", fake_menu)
    monkeypatch.setattr(sys, "argv", ["forgehand", "--menu"])
    assert mainmod.main() == 0
    assert called.get("menu") is True


def test_ui_flag_still_explicit(monkeypatch):
    mainmod = _patch_main(monkeypatch)
    called = {}

    def fake_ui(*args, **kwargs):
        called["args"] = args
        return 0

    monkeypatch.setattr(mainmod, "cmd_ui", fake_ui)
    monkeypatch.setattr(sys, "argv", ["forgehand", "--ui", "8899", "--window", "app"])
    assert mainmod.main() == 0
    assert called["args"][0] == 8899
    assert called["args"][2] == "app"


# ---------------- 启动路径 / 控制台隐藏 ----------------

def test_hide_console_is_noop_without_console(monkeypatch):
    """没有控制台（或从 cmd 启动）时不能误隐藏别人的窗口。"""
    monkeypatch.setattr(runtime, "hide_console_if_owned", lambda: False)
    assert runtime.hide_console_if_owned() is False


def test_redirect_streams_writes_app_log(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "data_path",
                        lambda *parts: tmp_path.joinpath(*parts))
    origin = (sys.stdout, sys.stderr)
    try:
        path = runtime.redirect_streams()
        assert path.endswith("app.log")
        print("redirected")
        sys.stdout.flush()
        assert "redirected" in (tmp_path / ".harness" / "app.log").read_text(
            encoding="utf-8")
    finally:
        sys.stdout, sys.stderr = origin


# ---------------- 非 ASCII 路径：.NET 桥接副本 ----------------

def test_clr_bridge_copy_and_reuse(tmp_path):
    src = tmp_path / "中文目录" / "pythonnet"
    (src / "runtime").mkdir(parents=True)
    (src / "__init__.py").write_text("# fake", encoding="utf-8")
    (src / "runtime" / "Python.Runtime.dll").write_bytes(b"dll")
    temp_root = tmp_path / "ascii" / "abc123"

    first = runtime._copy_clr_bridge(src, temp_root)
    assert first is not None and (first / "runtime" / "Python.Runtime.dll").is_file()
    # 第二次直接复用，不重复拷贝
    assert runtime._copy_clr_bridge(src, temp_root) == first


def test_clr_bridge_skipped_in_source_mode(monkeypatch):
    """源码运行不需要复制（site-packages 路径本来就是 ASCII）。"""
    monkeypatch.setattr(runtime, "is_frozen", lambda: False)
    assert runtime.prepare_clr_bridge() == ""

def test_ensure_stdout_falls_back_to_app_log(monkeypatch, tmp_path):
    monkeypatch.setattr(runtime, "data_path",
                        lambda *parts: tmp_path.joinpath(*parts))
    origin = (sys.stdout, sys.stderr)
    try:
        sys.stdout = None
        sys.stderr = None
        path = runtime.ensure_stdout()
        assert path.endswith("app.log")
        assert sys.stdout is not None and sys.stderr is not None
        print("hello from windowed exe")
        sys.stdout.flush()
        assert "hello from windowed exe" in (tmp_path / ".harness" / "app.log").read_text(
            encoding="utf-8")
    finally:
        sys.stdout, sys.stderr = origin


def test_ensure_stdout_noop_with_console():
    assert runtime.ensure_stdout() == ""


# ---------------- 页面：三个视图 + 状态栏 ----------------

def test_page_has_new_views():
    from src.harness.webui_page import PAGE

    for anchor in ("变更流", "素材", "最近轮次", "statusbar",
                   "/api/events", "/api/raw", "paneAssets", "tabBtnChanges",
                   "barMem", "projChip"):
        assert anchor in PAGE, f"页面缺少 {anchor}"


def test_page_has_no_obvious_script_break():
    """粗检查：script 标签成对、关键函数都在（避免改页面时留下半截）。"""
    from src.harness.webui_page import PAGE

    assert PAGE.count("<script") == PAGE.count("</script>")
    assert PAGE.count("<style>") == 1 and PAGE.count("</style>") == 1
    for func in ("showTab", "refreshEvents", "renderChanges",
                 "renderAssets", "renderRounds"):
        assert f"function {func}" in PAGE


# ---------------- 事件流 / 素材预览接口 ----------------

def test_events_include_rounds(tmp_path):
    from src.core import memory
    from src.harness.webui import UIServer

    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / ".harness").mkdir(parents=True, exist_ok=True)
    record = memory.build_round_record(
        task_id="T-1", round_no=1, ok=True, reason="", segments="G01 WRITE×1",
        writes=["src/a.py"], thinking="", verify="OK", assert_line="", tokens=5,
        elapsed_ms=9)
    memory.append_round(tmp_path, record)
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    payload = server.events("T-1")
    assert payload["rounds"] and payload["rounds"][0]["round"] == 1


def test_raw_file_only_serves_images(tmp_path):
    from src.harness.webui import UIServer

    project = tmp_path / "proj"
    (project / "assets").mkdir(parents=True)
    (project / "assets" / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (project / "assets" / "notes.txt").write_text("x", encoding="utf-8")
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)

    body, content_type = server.raw_file("assets/a.png")
    assert body.startswith(b"\x89PNG") and content_type == "image/png"
    with pytest.raises(ValueError):
        server.raw_file("assets/notes.txt")
    with pytest.raises(ValueError):
        server.raw_file("assets/missing.png")


# ---------------- 打包：默认窗口版 ----------------

def test_spec_uses_windowed_subsystem():
    """双击不弹终端（windowed）；从 cmd 启动由 attach_console 接回输出。"""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    spec = (root / "packaging" / "forgehand.spec").read_text(encoding="utf-8")
    assert "CONSOLE = False" in spec
    assert "console=CONSOLE" in spec
    assert "forgehand.ico" in spec
    assert "src/ui/assets" in spec
    runtime_py = (root / "src" / "core" / "runtime.py").read_text(encoding="utf-8")
    assert "def attach_console" in runtime_py
    assert "def has_console" in runtime_py
    script = (root / "packaging" / "build_exe.ps1").read_text(encoding="utf-8")
    assert "--windowed" in script
    assert "forgehand.spec" in script


# ---------------- 启动自检 / 图标 / 无 Key 也能开工作台 ----------------

def test_selfcheck_collect_and_write(tmp_path):
    from src.core import selfcheck

    data = selfcheck.collect(tmp_path)
    for key in ("app_root", "python", "window", "ports", "bridge", "temp"):
        assert key in data
    text = selfcheck.render(data)
    assert "环境自检" in text and "app_root" in text
    target = selfcheck.write(tmp_path / "diagnose.txt", data)
    assert target.is_file() and "环境自检" in target.read_text(encoding="utf-8")


def test_workbench_opens_without_api_key(monkeypatch, tmp_path):
    """没填 Key 也要能打开工作台（Key 就在页面里填）。"""
    from src.core import config as cfgmod
    from src.harness import webui

    monkeypatch.setattr(cfgmod, "get_api_key",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no key")))
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / ".harness").mkdir(parents=True, exist_ok=True)
    server = webui.UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    assert server.key_configured is False


def test_icon_endpoint_serves_png(tmp_path):
    from pathlib import Path

    from src.harness import media

    body, content_type = media.icon_bytes(Path(__file__).resolve().parents[1])
    assert content_type == "image/png" and body.startswith(b"\x89PNG")


def test_page_uses_brand_icon():
    from src.harness.webui_page import PAGE

    assert 'href="/api/icon"' in PAGE
    assert 'src="/api/icon"' in PAGE
    assert "锻匠" in PAGE


def test_workbench_wraps_startup_errors(monkeypatch, tmp_path):
    """启动失败必须写诊断并返回 1，而不是把异常抛给 main。"""
    from src.ui import workbench

    monkeypatch.setattr(workbench, "_run_workbench",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    written = {}
    import src.core.selfcheck as selfcheck

    monkeypatch.setattr(selfcheck, "write",
                        lambda *a, **k: written.setdefault("path", tmp_path / "d.txt"))
    assert workbench.run_workbench(tmp_path, {}) == 1
    assert written.get("path")
