"""自主完成率：定义、计算与展示。"""
from src.core import config as cfgmod
from src.harness import metrics
from src.harness.tasks import Task


def test_rate_counts_only_clean_done():
    tasks = [
        Task("T-1", "a", status="done"),
        Task("T-2", "b", status="done"),
        Task("T-3", "c", status="blocked"),
    ]
    tasks[1].resume_count = 2
    stats = metrics.summary(tasks)
    assert stats["done"] == 2
    assert stats["done_clean"] == 1
    assert stats["rate"] == 0.5
    assert stats["blocked"] == 1
    assert stats["resumes"] == 2


def test_rate_is_zero_without_done():
    stats = metrics.summary([Task("T-1", "a", status="pending")])
    assert stats["rate"] == 0.0
    assert "自主完成 0/0" in metrics.line(stats)


def test_state_and_page_expose_autonomy(tmp_path):
    from src.harness.webui import UIServer
    from src.harness.webui_page import PAGE

    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / ".harness").mkdir(parents=True, exist_ok=True)
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    server.store.add(Task("T-1", "a", status="done"))
    server.store.save()
    state = server.state()
    assert state["autonomy"]["done"] == 1
    assert state["autonomy"]["done_clean"] == 1
    assert "barAuto" in PAGE
    assert "autonomy" in PAGE


def test_human_hint_count_is_measured():
    tasks = [Task("T-1", "a", status="done")]
    tasks[0].hint_count = 2
    stats = metrics.summary(tasks)
    assert stats["hints"] == 2
    assert "补意图 2 次" in metrics.line(stats)


def test_add_hint_increments_and_persists(tmp_path):
    from src.harness.webui import UIServer

    project = tmp_path / "proj"
    project.mkdir()
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    task = Task("T-1", "a")
    server.store.add(task)
    server.store.save()
    server.add_hint("T-1", "换个说法")
    server.add_hint("T-1", "再具体一点")
    again = server.store.get("T-1")
    assert again.hint_count == 2
    payload = again.to_dict()
    assert payload["hint_count"] == 2
    assert Task.from_dict(payload).hint_count == 2
