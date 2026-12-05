"""链外插件：事件 / PLG-01 投影 / PLG-03 端点 Profile。"""
import json

from src.core import config as cfgmod
from src.harness import plugin_events, plugins_api, replay
from src.harness.tasks import Task
from src.harness.webui import UIServer


def _server(tmp_path, monkeypatch):
    monkeypatch.setattr(plugins_api.cfgmod, "save_config",
                        lambda cfg, root=None: None)
    project = tmp_path / "proj"
    project.mkdir()
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    return UIServer(tmp_path, conf, project=project, port=0)


def test_resource_import_writes_plugin_event_and_replays(tmp_path):
    from src.harness import resources

    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "index.json").write_text(json.dumps({
        "id": "plg-turtle", "name": "Python 库", "type": "snippets",
        "language": "python", "items": [{"trigger": "turtle", "insert": "import turtle"}]},
        ensure_ascii=False), encoding="utf-8")
    resources.add(tmp_path, pack)
    entries = plugin_events.recent(tmp_path)
    assert any(item["plugin"] == "PLG-02" and "plg-turtle" in item["message"]
               for item in entries)
    steps = replay.build(tmp_path, "T-1")["steps"]
    assert any(s["tag"] == "[plugin]" and "PLG-02" in s["message"] for s in steps)


def test_endpoint_profiles_save_and_activate(tmp_path, monkeypatch):
    server = _server(tmp_path, monkeypatch)
    plugins_api.handle(server, {"action": "save", "name": "corp",
                                "base_url": "https://llm.example/v1",
                                "model": "corp-model"})
    assert plugins_api.handle(server, {"action": "profiles"})["profiles"] == ["corp"]
    plugins_api.handle(server, {"action": "activate", "name": "corp"})
    assert server.config["model"]["base_url"] == "https://llm.example/v1"
    assert server.config["model"]["model"] == "corp-model"
    assert server.config["active_profile"] == "corp"


def test_projection_three_views(tmp_path, monkeypatch):
    server = _server(tmp_path, monkeypatch)
    task = Task("T-1", "写一篇小小说", profile="writing", status="done")
    server.store.add(task)
    ws = tmp_path / ".worktrees" / "T-1"
    ws.mkdir(parents=True)
    (ws / "article.md").write_text("# 标题\n\n正文第一段。\n", encoding="utf-8")
    data = plugins_api.handle(server, {"action": "projection", "task_id": "T-1"})
    views = data["views"]
    assert data["source"] == "article.md"
    assert "正文第一段" in views["screen"] and "正文第一段" in views["print"]
    assert "@media print" in views["print"]
    assert "正文第一段" in views["board"]


def test_page_has_projection_button():
    from src.harness.webui_page import PAGE

    assert "showProjection" in PAGE and "链尾投影" in PAGE
    assert "srcdoc" in PAGE and "sandbox" in PAGE


def test_replay_filters_plugin_by_task_and_sorts(tmp_path):
    plugin_events.record(tmp_path, "PLG-02", "全局接入")
    for index in range(40):
        plugin_events.record(tmp_path, "PLG-01", f"别的任务 {index}", task_id="T-2")
    steps = replay.build(tmp_path, "T-1")["steps"]
    plugin = [s for s in steps if s["tag"] == "[plugin]"]
    assert len(plugin) == 1 and "全局接入" in plugin[0]["message"]


def test_html_projection_renders_not_escaped(tmp_path, monkeypatch):
    server = _server(tmp_path, monkeypatch)
    task = Task("T-1", "做页面", status="done")
    server.store.add(task)
    ws = tmp_path / ".worktrees" / "T-1"
    ws.mkdir(parents=True)
    (ws / "index.html").write_text(
        "<style>p{color:red}</style><h2>标题</h2><p>正文</p>", encoding="utf-8")
    data = plugins_api.handle(server, {"action": "projection", "task_id": "T-1"})
    views = data["views"]
    assert "<h2>标题</h2>" in views["screen"]
    assert "&lt;h2&gt;" not in views["screen"]
    assert "<h2>" not in views["board"] and "color:red" not in views["board"]
    assert "<base href=" in views["screen"]
