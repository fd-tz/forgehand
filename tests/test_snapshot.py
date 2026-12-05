"""v1.3 续跑快照：客观区、引导区与 B 方案指纹作废。"""
import json

from src.core import config as cfgmod
from src.core.rhythm import RoundRhythm, content_hash
from src.core.tools import ToolContext
from src.harness import snapshot
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def make_snapshot(tmp_path, ws):
    target = ws / "a.py"
    target.write_text("v1", encoding="utf-8")
    reads = {"a.py": {"chars": 2, "sha": content_hash(target)}}
    rhythm = RoundRhythm()
    for _ in range(12):
        rhythm.record("read_file")
    payload = snapshot.build(
        Task("T-1", "测试任务"), "loop_detected", rhythm,
        reads=reads, writes=["tests/test_a.py"], thinking="下一步补碰撞测试",
        verify="FAILED test_a.py", spent_tokens=12345,
    )
    snapshot.save(tmp_path, "T-1", payload)
    return reads


def test_snapshot_contains_objective_and_guidance(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    make_snapshot(tmp_path, ws)
    text = snapshot.prepare_for_resume(tmp_path, Task("T-1", "测试任务"), ws)
    assert "续跑快照" in text
    assert "段序列" in text
    assert "最后 thinking" in text
    assert "无需重读" in text
    assert "a.py" in text
    assert "12345" in text


def test_changed_file_invalidates_only_that_guidance(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    make_snapshot(tmp_path, ws)
    (ws / "a.py").write_text("v2", encoding="utf-8")
    text = snapshot.prepare_for_resume(tmp_path, Task("T-1", "测试任务"), ws)
    assert "已变化" in text
    assert "作废" in text
    assert "无需重读且指纹未变" not in text


def test_deleted_file_is_marked_missing(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    make_snapshot(tmp_path, ws)
    (ws / "a.py").unlink()
    text = snapshot.prepare_for_resume(tmp_path, Task("T-1", "测试任务"), ws)
    assert "已不存在" in text


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_loop_abort_saves_snapshot(tmp_path, monkeypatch):
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c", "name": "list_files",
                                             "arguments": "{}"}]))
    loop.tasks.add(Task("T-1", "x", acceptance={"commands": ["python -m pytest -q"]}))
    loop.run_next()
    data = snapshot.load(tmp_path, "T-1")
    assert data is not None
    assert data["reason"] in ("stalled", "self_proof_failed")
    assert "READ" in data["segments"]


def test_resume_snapshot_is_last_user_message(tmp_path):
    loop = build_loop(tmp_path)
    loop.pending_resume_snapshot = "SNAP-OBJECTIVE"
    captured = {}

    def fake_call(task, role):
        captured["history"] = [dict(m) for m in loop.history]
        raise RuntimeError("capture")

    loop._call_model = fake_call
    ctx = ToolContext(workspace=loop.workspace, role="single")
    try:
        loop._run_one_round(Task("T-1", "x"), ctx)
    except RuntimeError as exc:
        assert "capture" in str(exc)
    assert captured["history"][-1] == {"role": "user", "content": "SNAP-OBJECTIVE"}


def test_export_waits_for_all_children(tmp_path):
    """v1.3 R4：子任务不各自导出，根任务等子任务全完成再导出一次。"""
    loop = build_loop(tmp_path)
    parent = Task("T-1", "父任务")
    child = Task("T-2", "子任务", parent="T-1",
                 acceptance={"commands": ["python -m pytest -q"]})
    loop.tasks.add(parent)
    loop.tasks.add(child)
    assert not loop._export_allowed(child)
    assert not loop._export_allowed(parent)
    loop.tasks.change_status("T-2", "in_progress")
    loop.tasks.change_status("T-2", "done")
    assert loop._export_allowed(parent)


def test_snapshot_is_json_serializable(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    path = make_snapshot(tmp_path, ws)
    raw = json.loads((tmp_path / ".harness" / "snapshots" / "T-1.json")
                     .read_text(encoding="utf-8"))
    assert raw["reason"] == "loop_detected"
    assert path is not None
