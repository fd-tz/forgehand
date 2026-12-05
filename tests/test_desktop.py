"""打包准备：运行形态、独立窗口、验收用的 Python 解析。"""
import sys
import types
from pathlib import Path

import pytest

from src.core import desktop, profile, runtime

ROOT = Path(__file__).resolve().parents[1]


# ---------------- 运行形态 ----------------

def test_source_mode_roots_are_project_root():
    assert runtime.is_frozen() is False
    assert runtime.app_root() == ROOT
    assert runtime.bundle_root() == ROOT
    assert runtime.resource_path("config.example.json") == ROOT / "config.example.json"


def test_frozen_mode_separates_app_root_and_bundle(monkeypatch, tmp_path):
    """exe 形态：配置写在 exe 旁边，只读资源来自 _MEIPASS。"""
    exe = tmp_path / "dist" / "Forgehand.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    meipass = tmp_path / "meipass"
    meipass.mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)

    assert runtime.is_frozen() is True
    assert runtime.app_root() == exe.parent
    assert runtime.bundle_root() == meipass
    assert runtime.resource_path("src", "prompts") == meipass / "src" / "prompts"
    assert runtime.data_path("config.json") == exe.parent / "config.json"


def test_python_executable_prefers_configured_path(monkeypatch, tmp_path):
    fake = tmp_path / "python.exe"
    fake.write_text("", encoding="utf-8")
    monkeypatch.setattr(runtime, "is_frozen", lambda: True)
    assert runtime.python_executable(configured=str(fake)) == str(fake)


def test_translate_python_keeps_non_python_commands():
    assert runtime.translate_python(["ruff", "check"]) == ["ruff", "check"]
    assert runtime.translate_python([]) == []


def test_translate_python_requires_interpreter_in_frozen_mode(monkeypatch):
    monkeypatch.setattr(runtime, "is_frozen", lambda: True)
    monkeypatch.setattr(runtime, "python_executable", lambda *a, **k: None)
    with pytest.raises(RuntimeError, match="找不到可用的 Python"):
        runtime.translate_python(["python", "-m", "pytest"])


def test_translate_python_rewrites_only_argv0(monkeypatch):
    monkeypatch.setattr(runtime, "is_frozen", lambda: True)
    monkeypatch.setattr(runtime, "python_executable",
                        lambda *a, **k: r"C:\Python313\python.exe")
    out = runtime.translate_python(["python", "-m", "pytest", "tests/", "-q"])
    assert out[0] == r"C:\Python313\python.exe"
    assert out[1:] == ["-m", "pytest", "tests/", "-q"]


def test_venv_python_is_discovered(tmp_path):
    scripts = tmp_path / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    exe = scripts / "python.exe"
    exe.write_text("", encoding="utf-8")
    assert runtime.venv_python(tmp_path) == str(exe)


def test_store_stub_is_not_treated_as_python(monkeypatch):
    """WindowsApps 里的 python.exe 若是商店存根（跑不了），必须跳过。"""
    stub = r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\python.exe"
    real = r"C:\Python313\python.exe"
    monkeypatch.setattr(runtime, "is_frozen", lambda: True)
    monkeypatch.setattr(runtime, "configure_python", lambda path: None)
    monkeypatch.setattr(runtime, "_configured_python", "")
    monkeypatch.setattr(runtime.shutil, "which",
                        lambda name: {"python": stub, "python3": real}.get(name))
    monkeypatch.setattr(runtime, "_probe_python",
                        lambda candidate: real if candidate == real else None)
    assert runtime.python_executable() == real


def test_probe_returns_real_interpreter_not_alias(monkeypatch):
    """别名能用时也要落到它自报的 sys.executable 上（日志里才追得动）。"""
    monkeypatch.setattr(runtime, "is_frozen", lambda: True)
    monkeypatch.setattr(runtime, "configure_python", lambda path: None)
    monkeypatch.setattr(runtime, "_configured_python", "")
    monkeypatch.setattr(runtime.shutil, "which",
                        lambda name: r"C:\WindowsApps\python.exe" if name == "python" else None)
    monkeypatch.setattr(runtime, "_probe_python",
                        lambda candidate: r"C:\Python313\python.exe")
    assert runtime.python_executable() == r"C:\Python313\python.exe"


def test_no_usable_python_means_none(monkeypatch):
    monkeypatch.setattr(runtime, "is_frozen", lambda: True)
    monkeypatch.setattr(runtime, "configure_python", lambda path: None)
    monkeypatch.setattr(runtime, "_configured_python", "")
    monkeypatch.setattr(runtime.shutil, "which",
                        lambda name: r"C:\WindowsApps\python.exe")
    monkeypatch.setattr(runtime, "_probe_python", lambda candidate: None)
    assert runtime.python_executable() is None


# ---------------- 独立窗口 ----------------

def test_backend_auto_prefers_webview(monkeypatch):
    monkeypatch.setattr(desktop, "webview_available", lambda: True)
    assert desktop.select_backend("auto") == "webview"
    assert desktop.select_backend("webview") == "webview"


def test_backend_falls_back_to_app_then_browser(monkeypatch):
    monkeypatch.setattr(desktop, "webview_available", lambda: False)
    monkeypatch.setattr(desktop, "edge_app_candidates", lambda: ["C:/Edge/msedge.exe"])
    assert desktop.select_backend("auto") == "app"
    monkeypatch.setattr(desktop, "edge_app_candidates", lambda: [])
    assert desktop.select_backend("auto") == "browser"


def test_explicit_webview_mode_fails_loudly(monkeypatch):
    monkeypatch.setattr(desktop, "webview_available", lambda: False)
    with pytest.raises(desktop.WindowError, match="pywebview"):
        desktop.select_backend("webview")


def test_open_window_uses_webview(monkeypatch):
    calls = {}

    fake = types.ModuleType("webview")

    def create_window(title, url, **kwargs):
        calls["window"] = (title, url, kwargs)
        return object()

    def start(**kwargs):
        calls["start"] = kwargs

    fake.create_window = create_window
    fake.start = start
    monkeypatch.setitem(sys.modules, "webview", fake)
    monkeypatch.setattr(desktop, "webview_available", lambda: True)

    used = desktop.open_window("http://127.0.0.1:8787", "Forgehand",
                               mode="auto", width=1200, height=800)
    assert used == "webview"
    assert calls["window"][1] == "http://127.0.0.1:8787"
    assert calls["window"][2]["width"] == 1200
    # 显式指定 WebView2 内核，避免落到老 IE 内核
    assert calls["start"].get("gui") == "edgechromium"


def test_open_window_browser_requires_webbrowser(monkeypatch):
    monkeypatch.setattr(desktop, "webview_available", lambda: False)
    monkeypatch.setattr(desktop, "edge_app_candidates", lambda: [])
    monkeypatch.setattr(desktop.webbrowser, "open", lambda url: False)
    with pytest.raises(desktop.WindowError, match="窗口打不开"):
        desktop.open_window("http://127.0.0.1:8787", mode="browser")


def test_webview_failure_falls_back_to_app(monkeypatch):
    """装了 pywebview 但 WebView2 运行库坏了：auto 要能退到 app 档。"""
    import subprocess

    class FakeProc:
        def wait(self):
            return 0

    def boom(*args, **kwargs):
        raise RuntimeError("WebView2 runtime missing")

    monkeypatch.setattr(desktop, "webview_available", lambda: True)
    monkeypatch.setattr(desktop, "_open_webview", boom)
    monkeypatch.setattr(desktop, "edge_app_candidates", lambda: ["C:/Edge/msedge.exe"])
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: FakeProc())
    assert desktop.open_window("http://127.0.0.1:8787", mode="auto") == "app"


def test_explicit_webview_failure_reports_reason(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("WebView2 runtime missing")

    monkeypatch.setattr(desktop, "webview_available", lambda: True)
    monkeypatch.setattr(desktop, "_open_webview", boom)
    with pytest.raises(desktop.WindowError, match="WebView2 runtime missing"):
        desktop.open_window("http://127.0.0.1:8787", mode="webview")


def test_open_window_app_mode_does_not_block(monkeypatch):
    import subprocess

    class FakeProc:
        def wait(self):
            raise AssertionError("wait=False 时不该阻塞")

    monkeypatch.setattr(desktop, "edge_app_candidates", lambda: ["C:/Edge/msedge.exe"])
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: FakeProc())
    used = desktop.open_window("http://127.0.0.1:8787", mode="app", wait=False)
    assert used == "app"


def test_webui_open_window_delegates(monkeypatch, tmp_path):
    """工作台再开窗口只走 app/browser，不碰主线程的 WebView2。"""
    from src.harness import webui

    # 用临时根，绝不碰真实 .harness（测试污染过一次任务库）
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / ".harness").mkdir(parents=True, exist_ok=True)
    server = webui.UIServer(tmp_path, {"workspace": "."}, project=project, port=0)
    server.url = "http://127.0.0.1:9999"
    seen = {}
    monkeypatch.setattr(desktop, "open_window",
                        lambda url, *a, **k: seen.setdefault("url", url) or "app")
    assert server.open_window() == "http://127.0.0.1:9999"
    assert seen["url"] == "http://127.0.0.1:9999"


# ---------------- prompt 模板随包 ----------------

def test_scene_templates_are_bundled():
    for name in ("code_agent.md", "research_agent.md", "writing_agent.md"):
        path = profile.bundled_scene_dir() / name
        assert path.is_file(), f"缺少随包模板 {name}"
        text = path.read_text(encoding="utf-8")
        # 没有占位符的模板等于注入失效（历史踩过）
        assert "{task_id}" in text and "{lessons}" in text


def test_seed_prompt_templates_into_harness(tmp_path):
    created = profile.seed_prompt_templates(tmp_path)
    assert "code_agent.md" in created
    seeded = tmp_path / profile.PROMPT_DIR_NAME / "code_agent.md"
    assert seeded.is_file()
    # 用户改过的模板不能被覆盖
    seeded.write_text("自定义", encoding="utf-8")
    assert profile.seed_prompt_templates(tmp_path) == []
    assert seeded.read_text(encoding="utf-8") == "自定义"


def test_load_prompt_template_prefers_user_copy(tmp_path):
    (tmp_path / profile.PROMPT_DIR_NAME).mkdir(parents=True)
    (tmp_path / profile.PROMPT_DIR_NAME / "code_agent.md").write_text(
        "用户模板 {task_id}", encoding="utf-8")
    scene = profile.load_profile(tmp_path, "code")
    assert profile.load_prompt_template(tmp_path, scene) == "用户模板 {task_id}"


def test_packaging_files_exist():
    for rel in ("packaging/forgehand.spec", "packaging/forgehand_entry.py",
                "packaging/build_exe.ps1", "packaging/README.md"):
        assert (ROOT / rel).is_file(), f"缺少打包文件 {rel}"
    spec = (ROOT / "packaging" / "forgehand.spec").read_text(encoding="utf-8")
    assert "src/prompts" in spec and "config.example.json" in spec


def test_app_fallback_calls_on_start(monkeypatch):
    called = []
    monkeypatch.setattr(desktop, "webview_available", lambda: False)
    monkeypatch.setattr(desktop, "edge_app_candidates", lambda: ["edge.exe"])
    monkeypatch.setattr(desktop, "_open_app_window", lambda *a, **k: None)
    used = desktop.open_window("http://127.0.0.1:8787", mode="auto",
                               on_start=lambda: called.append("closed"))
    assert used == "app" and called == ["closed"]


def test_app_fallback_calls_on_start_before_blocking(monkeypatch):
    events = []
    monkeypatch.setattr(desktop, "webview_available", lambda: False)
    monkeypatch.setattr(desktop, "edge_app_candidates", lambda: ["edge.exe"])
    def blocking(*a, **k):
        events.append("window")
    monkeypatch.setattr(desktop, "_open_app_window", blocking)
    desktop.open_window("http://127.0.0.1:8787", mode="auto",
                        on_start=lambda: events.append("closed"))
    assert events == ["closed", "window"]
