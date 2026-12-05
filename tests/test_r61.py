"""R61：便携版首次打开不把 exe 所在目录当项目树。"""
from src.core import config as cfgmod
from src.harness import workspace
from src.harness.webui import UIServer


def test_initial_project_is_safe_for_app_dir(tmp_path, monkeypatch):
    app = tmp_path / "app"
    app.mkdir()
    (app / "Forgehand.exe").write_bytes(b"x")
    safe = tmp_path / "safe_work"
    monkeypatch.setenv("FORGEHAND_WORKSPACE_DIR", str(safe))
    project = workspace.initial_project(app)
    assert project == safe.resolve()
    assert project.is_dir()


def test_initial_project_safe_for_source_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGEHAND_WORKSPACE_DIR", str(tmp_path / "safe"))
    assert workspace.initial_project(tmp_path) == (tmp_path / "safe").resolve()


def test_server_does_not_default_to_exe_dir(tmp_path, monkeypatch):
    app = tmp_path / "app"
    app.mkdir()
    (app / "Forgehand.exe").write_bytes(b"x")
    (app / "config.json").write_text("{}", encoding="utf-8")
    (app / ".harness").mkdir()
    safe = tmp_path / "safe_work"
    monkeypatch.setenv("FORGEHAND_WORKSPACE_DIR", str(safe))
    server = UIServer(app, cfgmod.load_config(), project=None, port=0)
    assert server.project == safe.resolve()
    assert server.project != app.resolve()
    assert server.list_dir("") == []


def test_app_dir_blocked_even_with_code(tmp_path):
    from src.harness import preflight
    from src.harness.tasks import Task

    (tmp_path / "Forgehand.exe").write_bytes(b"x")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "snake.py").write_text("x=1", encoding="utf-8")
    task = Task("T-1", "改一下贪吃蛇", profile="code")
    assert "程序目录" in preflight.check(task, tmp_path)
