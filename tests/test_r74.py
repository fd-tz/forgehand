"""R74：blocked 任务重新外部验收。"""
from src.core import config as cfgmod
from src.harness import recheck
from src.harness.tasks import Task
from src.harness.webui import UIServer


def test_recheck_marks_passed_blocked_task_done(tmp_path):
    project = tmp_path / "proj"; project.mkdir()
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    task = Task("T-1", "验证", status="blocked", acceptance={
        "commands": ["python -c \"print('ok')\""], "assert_points": ["ok"]})
    server.store.add(task)
    data = recheck.recheck(server, "T-1")
    assert data["passed"] is True
    assert server.store.get("T-1").status == "done"


def test_page_has_recheck_button():
    from src.harness.webui_page import PAGE
    assert "recheckTask" in PAGE and "/api/recheck" in PAGE
