"""本地 Web 工作台：项目文件读写与任务状态 API。"""
import json
import urllib.error
import urllib.request
from urllib.parse import quote

import pytest

from src.core import config as cfgmod
from src.harness.tasks import Task
from src.harness.webui import UIServer


def request(base, path, method="GET", data=None):
    body = None
    headers = {}
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=body, headers=headers,
                                 method=method)
    with urllib.request.urlopen(req, timeout=5) as response:
        return response.read().decode("utf-8")


def test_ui_serves_file_api_and_blocks_traversal(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "hello.txt").write_text("v1", encoding="utf-8")
    (project / "sub").mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    base = server.start()
    try:
        assert "Forgehand" in request(base, "/")
        state = json.loads(request(base, "/api/state"))
        assert state["project"] == str(project.resolve())
        assert state["desktop_notifications"] is True
        entries = json.loads(request(base, "/api/files"))["entries"]
        assert any(e["name"] == "hello.txt" for e in entries)
        browse = json.loads(request(base, "/api/browse?path="))
        assert browse["current"] == ""
        assert any(d["name"] == "sub" for d in browse["dirs"])
        with pytest.raises(urllib.error.HTTPError):
            request(base, "/api/browse?path=" + quote(str(tmp_path)))
        assert json.loads(request(base, "/api/file?path=hello.txt"))["content"] == "v1"

        request(base, "/api/file", "POST",
                {"path": "hello.txt", "content": "v2"})
        assert (project / "hello.txt").read_text(encoding="utf-8") == "v2"

        with pytest.raises(urllib.error.HTTPError):
            request(base, "/api/file?path=../secret.txt")
    finally:
        server.stop()


def test_rework_creates_new_task_and_supersedes_old(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task(
        "T-9", "失败任务", status="blocked",
        acceptance={"commands": ["python -m pytest -q"]}))
    started = []
    monkeypatch.setattr(server, "start_run", lambda task_id, mode="run": started.append(task_id))
    new_id = server.rework_task("T-9", "不要用递归，改用循环")
    assert new_id.startswith("RW-")
    assert started == [new_id]
    assert server.store.get("T-9").status == "superseded"
    assert server.store.get(new_id).title.startswith("回炉:")
    assert server.store.get(new_id).human_hint == "不要用递归，改用循环"


def test_recover_mode_normalizes_stale_blocked_detail(tmp_path, monkeypatch):
    """详情卡停在 in_progress、服务端其实是 blocked 时，recover 不能误走 run。"""
    import time

    from src.harness import webui

    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "任务", status="blocked", last_abort="llm_error",
                          acceptance={"commands": ["python -m pytest -q"]}))
    calls = []

    class FakeLoop:
        def __init__(self, *args, **kwargs):
            pass

        def resume(self, task_id):
            calls.append(("resume", task_id))
            return None

        def _execute_task(self, task):
            calls.append(("run", task.id))
            return None

    monkeypatch.setattr(webui.cfgmod, "get_api_key", lambda: "sk-test")
    monkeypatch.setattr(webui, "RalphLoop", FakeLoop)
    server.start_run("T-1", "recover")
    for _ in range(50):
        if not server.running:
            break
        time.sleep(0.02)
    assert calls == [("resume", "T-1")]


def test_ui_auto_mode_splits_root_before_running(tmp_path, monkeypatch):
    import time

    from src.harness import webui

    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "大任务", acceptance={"commands": ["python -m pytest -q"]}))
    calls = []

    class FakeLoop:
        def __init__(self, *args, **kwargs):
            pass

        def run_pipeline(self, task_id):
            calls.append(("pipeline", task_id))
            return []

    monkeypatch.setattr(webui.cfgmod, "get_api_key", lambda: "sk-test")
    monkeypatch.setattr(webui, "RalphLoop", FakeLoop)
    server.start_run("T-1", "auto")
    for _ in range(50):
        if not server.running:
            break
        time.sleep(0.02)
    assert calls == [("pipeline", "T-1")]


def test_ui_split_mode_plans_blocked_root(tmp_path, monkeypatch):
    import time

    from src.harness import webui

    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "大任务", status="blocked",
                          last_abort="group_limit",
                          acceptance={"commands": ["python -m pytest -q"]}))
    calls = []

    class FakeLoop:
        def __init__(self, *args, **kwargs):
            pass

        def run_pipeline(self, task_id):
            calls.append(("pipeline", task_id))
            return []

    monkeypatch.setattr(webui.cfgmod, "get_api_key", lambda: "sk-test")
    monkeypatch.setattr(webui, "RalphLoop", FakeLoop)
    server.start_run("T-1", "split")
    for _ in range(50):
        if not server.running:
            break
        time.sleep(0.02)
    assert calls == [("pipeline", "T-1")]
    assert server.store.get("T-1").status == "in_progress"


def test_ui_diagnose_missing_task_returns_400(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    base = server.start()
    try:
        with pytest.raises(urllib.error.HTTPError) as exc:
            request(base, "/api/diagnose?task_id=not-exist")
        assert exc.value.code == 400
    finally:
        server.stop()


def test_rework_has_hard_limit(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "做计算器", acceptance={"commands": ["python -m pytest -q"]}))
    monkeypatch.setattr(server, "start_run", lambda *a, **k: None)
    for _ in range(3):
        server.rework_task("T-1")
    with pytest.raises(ValueError, match="上限"):
        server.rework_task("T-1")


def test_ui_infers_writing_profile(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    task = server.create_task("写一篇900字小说")
    assert task.profile == "writing"
    assert task.acceptance["commands"] == []
    code = server.create_task("写一个排序函数")
    assert code.profile == "code"


def test_ui_exports_story_to_desktop(tmp_path, monkeypatch):
    from src.core import export

    project = tmp_path / "proj"
    (project / "stories").mkdir(parents=True)
    (project / "stories" / "novel.md").write_text("正文", encoding="utf-8")
    desktop = tmp_path / "desktop"
    desktop.mkdir()
    monkeypatch.setattr(export, "detect_desktop", lambda: desktop)
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "写小说", profile="writing",
                          acceptance={"commands": [], "assert_points": ["完整"]}))
    result = server.export_outputs("T-1")
    assert result["files"] == 1
    assert (desktop / "FORGEHAND_成果" / "T-1-写小说" / "stories" / "novel.md").is_file()


def test_ui_exports_code_task_with_source_files(tmp_path, monkeypatch):
    from src.core import export

    project = tmp_path / "proj"
    (project / "src").mkdir(parents=True)
    (project / "src" / "app.py").write_text("print('hi')", encoding="utf-8")
    (project / "README.md").write_text("demo", encoding="utf-8")
    desktop = tmp_path / "desktop"
    desktop.mkdir()
    monkeypatch.setattr(export, "detect_desktop", lambda: desktop)
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "代码任务", acceptance={"commands": ["python -m pytest -q"]}))
    server.export_outputs("T-1")
    target = desktop / "FORGEHAND_成果" / "T-1-代码任务"
    assert (target / "src" / "app.py").is_file()
    assert (target / "README.md").is_file()
    launcher = target / "一键启动.bat"
    assert launcher.is_file()
    assert b"\r\n" in launcher.read_bytes()


def test_ui_local_python_diagnostic(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    assert server.check_python("ok.py", "x = 1\n")["ok"] is True
    bad = server.check_python("bad.py", "def x(:\n")
    assert bad["ok"] is False and bad["line"] >= 1
    assert server.check_python("note.md", "not python")["ok"] is True


def test_ui_can_set_key_without_echoing_it(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    captured = []
    monkeypatch.setattr(cfgmod, "set_api_key", lambda key: captured.append(key) or "keyring")
    assert server.set_key("sk-test-123") == "keyring"
    assert captured == ["sk-test-123"]
    assert server.state()["key_configured"] is True
    with pytest.raises(ValueError, match="不能为空"):
        server.set_key("")
    with pytest.raises(ValueError, match="ASCII"):
        server.set_key("sk-中文")


def test_delete_other_task_while_one_is_running(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "可删", acceptance={"commands": ["python -m pytest -q"]}))
    server.store.add(Task("T-2", "运行中", acceptance={"commands": ["python -m pytest -q"]}))
    server.running = True
    server.current_task_id = "T-2"
    assert server.delete_task("T-1") == 1
    assert all(t.id != "T-1" for t in server.store.tasks)
    with pytest.raises(ValueError, match="强制停止"):
        server.delete_task("T-2")


def test_rework_root_rewrites_whole_subtree(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "母任务", acceptance={"commands": ["python -m pytest -q"]}))
    server.store.add(Task("T-1-1", "子任务", parent="T-1",
                          acceptance={"commands": ["python -m pytest -q"]}))
    server.store.add(Task("T-1-1-1", "孙任务", parent="T-1-1",
                          acceptance={"commands": ["python -m pytest -q"]}))
    monkeypatch.setattr(server, "start_run", lambda *a, **k: None)
    new_id = server.rework_task("T-1")
    new_tasks = [t for t in server.store.tasks if t.id.startswith(new_id)]
    assert {t.parent for t in new_tasks} == {None, new_id, f"{new_id}-1"}
    assert server.store.get("T-1").status == "superseded"
    assert server.store.get("T-1-1").status == "superseded"
    assert server.store.get("T-1-1-1").status == "superseded"


def test_rework_child_only_rewrites_its_branch(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "母任务", acceptance={"commands": ["python -m pytest -q"]}))
    server.store.add(Task("T-1-1", "选中的子任务", parent="T-1",
                          acceptance={"commands": ["python -m pytest -q"]}))
    server.store.add(Task("T-1-2", "另一个分支", parent="T-1",
                          acceptance={"commands": ["python -m pytest -q"]}))
    monkeypatch.setattr(server, "start_run", lambda *a, **k: None)
    new_id = server.rework_task("T-1-1")
    remake = server.store.get(new_id)
    assert remake.parent == "T-1"
    assert server.store.get("T-1").status == "pending"
    assert server.store.get("T-1-2").status == "pending"
    assert server.store.get("T-1-1").status == "superseded"


def test_ui_can_delete_task(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "待删除", acceptance={"commands": ["python -m pytest -q"]}))
    assert server.delete_task("T-1") == 1
    assert all(t.id != "T-1" for t in server.store.tasks)
    assert (tmp_path / ".harness" / "tasks_archive.json").is_file()


def test_ui_can_add_hint(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "任务", acceptance={"commands": ["python -m pytest -q"]}))
    server.add_hint("T-1", "不要用递归")
    assert server.store.get("T-1").human_hint == "不要用递归"
    server.add_hint("T-1", "加空字符串处理")
    assert "加空字符串处理" in server.store.get("T-1").human_hint


def test_ui_can_create_task(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    base = server.start()
    try:
        data = json.loads(request(base, "/api/tasks", "POST", {"title": "做一个计算器"}))
        assert data["ok"] and data["id"].startswith("UI-")
        state = json.loads(request(base, "/api/state"))
        assert any(t["id"] == data["id"] for t in state["tasks"])
    finally:
        server.stop()
