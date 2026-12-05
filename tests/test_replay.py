"""回放视图：append-only 事件流的投影 + tag。"""
from src.core import memory
from src.harness import replay


def _seed(root, task_id="T-1"):
    memory.append_event(root, task_id, {
        "stage": "tool_call", "message": "write_file",
        "data": {"kind": "WRITE", "file": "src/a.py", "delta_add": 12,
                 "delta_del": 0, "hash": "abc123", "dup": False},
    })
    memory.append_event(root, task_id, {
        "stage": "tool_call", "message": "read_file",
        "data": {"kind": "READ", "file": "src/a.py", "delta_add": 0,
                 "delta_del": 0, "dup": True},
    })
    memory.append_event(root, "T-2", {
        "stage": "tool_call", "message": "write_file",
        "data": {"file": "other.py"},
    })


def test_replay_projects_only_this_task(tmp_path):
    _seed(tmp_path)
    data = replay.build(tmp_path, "T-1")
    assert len(data["steps"]) == 2
    assert all(step["tag"] == "[core-step]" for step in data["steps"])
    assert data["steps"][0]["file"] == "src/a.py"
    assert data["steps"][0]["delta"] == "12/0"
    assert data["steps"][1]["dup"] is True


def test_replay_empty_task_is_empty(tmp_path):
    data = replay.build(tmp_path, "nope")
    assert data["steps"] == [] and data["rounds"] == []


def test_page_has_replay_timeline():
    from src.harness.webui_page import PAGE

    for anchor in ("/api/replay", "生长回放", "[core-step]", "[plugin]"):
        assert anchor in PAGE, anchor
