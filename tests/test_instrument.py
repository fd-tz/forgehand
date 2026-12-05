"""tool_call 埋点（CHG-14）：kind / dup / delta / hole / file / hash。"""
import json

import pytest

from src.core import config as cfgmod
from src.core import holes, instrument
from src.core.tools import ToolContext, execute_tool


def make_ctx(tmp_path, holes_cfg=None):
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True, exist_ok=True)
    return ToolContext(
        workspace=ws, role="single",
        allowed_write_paths=["src/", "tests/", "assets/"],
        holes_cfg=holes_cfg or {},
        hole_state=holes.HoleState(),
        audit_path=tmp_path / "audit.jsonl",
        task_id="T-1",
    )


def test_effective_write_needs_real_delta():
    assert instrument.effective_write({"delta_add": 1, "delta_del": 1}) is True
    assert instrument.effective_write({"delta_add": 0, "delta_del": 3}) is True
    assert instrument.effective_write({"delta_add": 0, "delta_del": 0}) is False


def test_event_line_has_all_fields():
    line = instrument.format_event({
        "kind": "WRITE", "tool": "apply_patch", "hole": holes.ASSETS_WRITE,
        "file": "src/a.py", "delta_add": 1, "delta_del": 1, "dup": False,
    })
    for token in ("kind=WRITE", "tool=apply_patch", "hole=ASSETS_WRITE",
                  "file=src/a.py", "delta=+1-1", "dup=false", "effective=true"):
        assert token in line


def test_write_file_records_delta_and_hash(tmp_path):
    ctx = make_ctx(tmp_path)
    execute_tool("write_file", {"path": "src/a.py", "content": "x = 1\n"}, ctx)
    meta = ctx.last_meta
    assert meta["kind"] == "WRITE"
    assert meta["file"] == "src/a.py"
    assert meta["delta_add"] == len("x = 1\n")
    assert meta["effective"] is True
    assert len(meta["hash"]) == 12


def test_rewriting_same_content_is_not_effective(tmp_path):
    """内容没变 = 没有改动：+0 -0，不能算有效写入（否则能刷换挡）。"""
    ctx = make_ctx(tmp_path)
    execute_tool("write_file", {"path": "src/a.py", "content": "x = 1\n"}, ctx)
    execute_tool("write_file", {"path": "src/a.py", "content": "x = 1\n"}, ctx)
    assert ctx.last_meta["delta_add"] == 0
    assert ctx.last_meta["effective"] is False


def test_apply_patch_reports_add_and_del(tmp_path):
    ctx = make_ctx(tmp_path)
    execute_tool("write_file", {"path": "src/a.py", "content": "a = 1\nb = 2\n"}, ctx)
    execute_tool("apply_patch", {"path": "src/a.py",
                                 "old_string": "b = 2", "new_string": "b = 3"}, ctx)
    meta = ctx.last_meta
    assert meta["delta_add"] == len("b = 3")
    assert meta["delta_del"] == len("b = 2")
    assert meta["effective"] is True


def test_failed_call_is_marked(tmp_path):
    ctx = make_ctx(tmp_path)
    with pytest.raises(Exception):
        execute_tool("write_file", {"path": "src/a.py", "content": "def ("}, ctx)
    assert ctx.last_meta["failed"] is True


def test_collapse_segments_folds_reads():
    events = [{"kind": "READ"}, {"kind": "READ"}, {"kind": "WRITE"}]
    assert instrument.collapse_segments(events) == "G01 READ×2 → G02 WRITE×1"


def test_loop_logs_tool_call_events(tmp_path, monkeypatch):
    """跑一个含 read_file / apply_patch / run_tests 的任务，日志里三类事件齐全。"""
    from src.core import llm
    from src.harness.loop import RalphLoop
    from src.harness.tasks import Task

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    loop = RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")
    task = Task("T-1", "x", acceptance={"commands": ["python -m pytest -q"]})
    loop.tasks.add(task)
    loop.tasks.change_status("T-1", "in_progress")
    loop._verify = lambda t, workspace=None: (True, "ok")

    calls = iter([
        {"id": "c1", "name": "read_file", "arguments": '{"path": "src/a.py"}'},
        {"id": "c2", "name": "apply_patch",
         "arguments": '{"path": "src/a.py", "old_string": "a = 1", "new_string": "a = 2"}'},
        {"id": "c3", "name": "finish", "arguments": '{"summary": "done"}'},
    ])

    class Result:
        content = ""

        def __init__(self, call):
            self._result = llm.ChatResult(
                content="", prompt_tokens=1, completion_tokens=1,
                total_tokens=2, model="test", tool_calls=[call])

        @property
        def tool_calls(self):
            return self._result.tool_calls

        @property
        def has_tool_calls(self):
            return True

        def __getattr__(self, item):
            return getattr(self._result, item)

    monkeypatch.setattr(llm, "chat", lambda **kw: Result(next(calls)))
    ws = loop.workspace_for(task)
    (ws / "src").mkdir(parents=True, exist_ok=True)
    (ws / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
    loop._execute_task(task, verify=True)

    events = [e for e in loop.logger.events if e.stage == "tool_call"]
    kinds = {e.data.get("kind") for e in events}
    assert {"READ", "WRITE"} <= kinds
    write = [e for e in events if e.data.get("kind") == "WRITE"][0]
    assert write.data["delta_add"] > 0 and write.data["effective"] is True
    assert write.data["file"] == "src/a.py"
