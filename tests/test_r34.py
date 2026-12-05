"""R34：同一文件四轮连续写（长征·2026 收口回归，假模型）。"""
import json

from src.core import config as cfgmod
from src.core.llm import ChatResult
from src.core.tools import ToolContext
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def _call(tool, args, index):
    return ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                      total_tokens=2, model="test",
                      tool_calls=[{"id": f"c{index}", "name": tool,
                                   "arguments": json.dumps(args,
                                                           ensure_ascii=False)}])


def test_four_rounds_same_file_reads_previous_version(tmp_path, monkeypatch):
    loop = build_loop(tmp_path)
    task = Task("T-1", "四轮写同一个 HTML", acceptance={"commands": []})
    loop.tasks.add(task)
    loop._current_task = task
    rounds = [
        [("write_file", {"path": "src/index.html", "content": "<h1>v1</h1>"}),
         ("finish", {"summary": "1"})],
        [("read_file", {"path": "src/index.html"}),
         ("write_file", {"path": "src/index.html", "content": "<h1>v2</h1>"}),
         ("finish", {"summary": "2"})],
        [("read_file", {"path": "src/index.html"}),
         ("write_file", {"path": "src/index.html", "content": "<h1>v3</h1>"}),
         ("finish", {"summary": "3"})],
        [("read_file", {"path": "src/index.html"}),
         ("write_file", {"path": "src/index.html", "content": "<h1>v4</h1>"}),
         ("finish", {"summary": "4"})],
    ]
    queue = [item for group in rounds for item in group]
    counter = {"n": 0}

    def fake_chat(**kw):
        tool, args = queue[counter["n"]]
        counter["n"] += 1
        return _call(tool, args, counter["n"])

    monkeypatch.setattr("src.core.llm.chat", fake_chat)
    outputs = []
    original = loop._exec_and_record

    def wrapped(name, args, context):
        out = original(name, args, context)
        outputs.append(out)
        return out

    monkeypatch.setattr(loop, "_exec_and_record", wrapped)
    for _ in range(4):
        ctx = ToolContext(workspace=loop.workspace, role="single",
                          cache=loop.cache, externalize_threshold=2000,
                          allowed_write_paths=["src/"],
                          audit_path=tmp_path / "audit.jsonl")
        loop._run_one_round(task, ctx)

    assert (loop.workspace / "src" / "index.html").read_text(encoding="utf-8") == "<h1>v4</h1>"
    for previous in ("v1", "v2", "v3"):
        assert any(previous in text for text in outputs), previous
    assert task.hint_count == 0
    versions = tmp_path / ".harness" / "versions" / "T-1"
    assert versions.is_dir() and len(list(versions.iterdir())) >= 4
    lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    writes = [json.loads(line) for line in lines if '"write_file"' in line]
    assert len(writes) >= 4
    for entry in writes:
        for key in ("kind", "file", "content_hash", "hole", "delta", "dup"):
            assert key in entry
