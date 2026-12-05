"""R36：双击启动 splash + 任务工作区回退。"""
import json
import urllib.request
from pathlib import Path

from src.core import config as cfgmod
from src.core import runtime
from src.harness import artifacts
from src.harness.tasks import Task
from src.harness.webui import UIServer


def test_splash_asset_and_build_flag():
    root = Path(__file__).resolve().parents[1]
    assert (root / "packaging" / "splash.png").is_file()
    script = (root / "packaging" / "build_exe.ps1").read_text(encoding="utf-8")
    assert script.count("--splash") >= 1


def test_close_splash_is_safe_without_frozen():
    runtime.close_splash()  # 非打包环境静默 return


def test_describe_falls_back_to_project(tmp_path):
    project = tmp_path / "proj"
    (project / "docs").mkdir(parents=True)
    (project / "docs" / "article.md").write_text("# 文章\n", encoding="utf-8")
    (project / "docs" / "index.html").write_text("<h1>文章</h1>", encoding="utf-8")
    store = __import__("src.harness.tasks", fromlist=["TaskStore"]).TaskStore(
        tmp_path / ".harness" / "tasks.json")
    task = __import__("src.harness.tasks", fromlist=["Task"]).Task("T-2", "写")
    store.add(task)
    config = {"workspace": "./.worktrees/task-001"}
    info = artifacts.describe(tmp_path, config, task, store, project)
    assert info["workspace"] == str(project.resolve())
    assert info["doc"] == "docs/article.md"


def _http(base, path, method="GET", payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=body, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as response:
        return response.status, response.read().decode("utf-8")


def test_artifact_http_falls_back_to_project(tmp_path, monkeypatch):
    project = tmp_path / "install"
    (project / "docs").mkdir(parents=True)
    (project / "docs" / "article.md").write_text("# 文章\n", encoding="utf-8")
    (project / "docs" / "index.html").write_text("<h1>文章</h1>", encoding="utf-8")
    server = UIServer(project, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("UI-001", "写文章", profile="writing", status="done"))
    server.store.save()
    base = server.start()
    try:
        status, body = _http(base, "/api/artifacts?task_id=UI-001")
        data = json.loads(body)
        assert status == 200 and data["workspace"] == str(project.resolve())
        assert data["doc"] == "docs/article.md"
        status, body = _http(base, "/api/artifact", "POST",
                             {"action": "code", "task_id": "UI-001"})
        assert status == 200 and "文章" in json.loads(body)["content"]
        status, body = _http(base, "/preview/UI-001/docs/index.html")
        assert status == 200 and "文章" in body
        monkeypatch.setattr("os.startfile", lambda path: None, raising=False)
        status, body = _http(base, "/api/artifact", "POST",
                             {"action": "reveal", "task_id": "UI-001"})
        assert status == 200, body
    finally:
        server.stop()


def test_splash_closed_before_blocking_window():
    root = Path(__file__).resolve().parents[1]
    text = (root / "src" / "ui" / "workbench.py").read_text(encoding="utf-8")
    assert text.index("runtime.close_splash()") < text.index("used = desktop.open_window")
