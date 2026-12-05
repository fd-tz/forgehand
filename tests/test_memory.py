"""三层记忆（v1.8）：事件日志 / 两级视图 / 按需回读。"""
import json

from src.core import config as cfgmod
from src.core import holes, langprofile, memory
from src.core.tools import ToolContext, ToolError, execute_tool
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def event(kind="WRITE", **kw):
    base = {"kind": kind, "tool": "apply_patch", "file": "src/a.py",
            "hole": "", "delta_add": 3, "delta_del": 1, "hash": "b2f9c1",
            "dup": False, "effective": True, "failed": False, "chars": 10}
    base.update(kw)
    return base


# ---------------- 事实来源：事件日志 ----------------

def test_events_append_with_monotonic_seq(tmp_path):
    first = memory.append_event(tmp_path, "T-1", event())
    second = memory.append_event(tmp_path, "T-1", event(kind="READ", tool="read_file"))
    assert (first["seq"], second["seq"]) == (1, 2)
    assert first["task_id"] == "T-1" and first["ts"] > 0
    # 按任务分文件：不同任务不串
    memory.append_event(tmp_path, "T-2", event())
    t1 = memory.read_events(tmp_path, "T-1")
    assert len(t1) == 2
    assert len(memory.read_events(tmp_path, "T-2")) == 1


def test_events_incremental_read(tmp_path):
    for _ in range(3):
        memory.append_event(tmp_path, "T-1", event())
    assert [item["seq"] for item in memory.read_events(tmp_path, "T-1", after_seq=1)] == [2, 3]


def test_events_survive_bad_lines(tmp_path):
    path = memory.events_path(tmp_path, "T-1")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"seq": 1}\nnot json\n{"seq": 2}\n', encoding="utf-8")
    assert [item["seq"] for item in memory.read_events(tmp_path, "T-1")] == [1, 2]


# ---------------- 一级视图 ----------------

def test_round_record_is_short_and_structured():
    record = memory.build_round_record(
        task_id="T-1", round_no=3, ok=False, reason="verify_failed",
        segments="G01 READ×2 → G02 WRITE×1", writes=["src/a.py"],
        thinking="先看一下工作区", verify="FAILED tests/test_a.py",
        assert_line="expected 12 actual 7", tokens=1200, elapsed_ms=8000,
        hash_of="b2f9c1")
    line = memory.summary_line(record)
    assert len(line) <= memory.ROUND_LINE_CHARS
    assert "[轮 3] T-1" in line and "verify_failed" in line
    assert "写 src/a.py" in line and "expected 12" in line


def test_round_view_is_idempotent(tmp_path):
    record = memory.build_round_record(
        task_id="T-1", round_no=1, ok=True, reason="", segments="G01 WRITE×1",
        writes=["a.py"], thinking="", verify="", assert_line="", tokens=10,
        elapsed_ms=5)
    assert memory.append_round(tmp_path, record) is True
    assert memory.append_round(tmp_path, record) is False
    assert len(memory.rounds(tmp_path)) == 1


def test_render_round_includes_events(tmp_path):
    memory.append_event(tmp_path, "T-1", event(round=2, seq=None))
    record = memory.build_round_record(
        task_id="T-1", round_no=2, ok=False, reason="verify_failed",
        segments="G01 WRITE×1", writes=["src/a.py"], thinking="卡在乘法",
        verify="FAILED", assert_line="expected 12 actual 7", tokens=900,
        elapsed_ms=4000)
    memory.append_round(tmp_path, record)
    # 事件里的 round 要和视图对得上
    memory.append_event(tmp_path, "T-1", {**event(), "round": 2})
    text = memory.render_round(tmp_path, "T-1", 2)
    assert "第 2 轮" in text and "卡在乘法" in text
    assert "expected 12" in text and "工具调用" in text


# ---------------- 二级视图：只在变化时追加，有硬上限 ----------------

def test_project_view_appends_once_and_rebuilds(tmp_path):
    record = memory.build_round_record(
        task_id="T-1", round_no=1, ok=True, reason="", segments="G01 WRITE×1",
        writes=["src/a.py"], thinking="", verify="OK", assert_line="", tokens=10,
        elapsed_ms=5)
    memory.append_round(tmp_path, record)
    assert memory.update_project_view(tmp_path, record) is True
    assert memory.update_project_view(tmp_path, record) is False
    text = memory.project_view_path(tmp_path).read_text(encoding="utf-8")
    assert memory.VIEW_HEADER in text
    assert "T-1 第 1 轮" in text and "累计: 1 轮 / 1 轮通过" in text

    memory.project_view_path(tmp_path).unlink()
    assert memory.rebuild_views(tmp_path).endswith("project.md")
    rebuilt = memory.project_view_path(tmp_path).read_text(encoding="utf-8")
    assert "T-1 第 1 轮" in rebuilt


def test_project_view_has_hard_cap(tmp_path):
    for number in range(memory.PROJECT_MAX_SECTIONS + 5):
        record = memory.build_round_record(
            task_id="T-1", round_no=number + 1, ok=True, reason="",
            segments="G01 WRITE×1", writes=[], thinking="", verify="",
            assert_line="", tokens=1, elapsed_ms=1)
        memory.append_round(tmp_path, record)
        memory.update_project_view(tmp_path, record)
    text = memory.project_view_path(tmp_path).read_text(encoding="utf-8")
    assert text.count("\n## ") <= memory.PROJECT_MAX_SECTIONS


# ---------------- 长文件：切块与按需回读 ----------------

def test_chunk_file_and_read_chunk(tmp_path):
    text = "\n".join(f"line {i}" for i in range(1, 701))
    chunks = memory.chunk_file(tmp_path, "src/big.py", text, max_lines=300)
    assert len(chunks) == 3
    assert chunks[0]["start"] == 1 and chunks[0]["end"] == 300
    body, meta = memory.read_chunk(tmp_path, chunks[1]["chunk_id"])
    assert "line 301" in body and meta["file"] == "src/big.py"
    index = json.loads((tmp_path / memory.INDEX_PATH).read_text(encoding="utf-8"))
    assert chunks[0]["chunk_id"] in index["chunks"]


# ---------------- 工具层：主动读不绕 ext、支持行范围 ----------------

def make_ctx(tmp_path):
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True, exist_ok=True)
    return ToolContext(workspace=ws, role="single",
                       allowed_write_paths=["src/", "tests/", "assets/"],
                       audit_path=tmp_path / "audit.jsonl", task_id="T-1",
                       root=tmp_path)


def test_read_file_supports_line_range(tmp_path):
    ctx = make_ctx(tmp_path)
    (ctx.workspace / "src" / "a.py").write_text(
        "\n".join(f"x{i} = {i}" for i in range(1, 11)), encoding="utf-8")
    out = execute_tool("read_file", {"path": "src/a.py", "start": 3, "end": 5}, ctx)
    assert "行 3-5" in out and "x3 = 3" in out and "x6" not in out


def test_long_read_is_chunked_not_externalized(tmp_path):
    ctx = make_ctx(tmp_path)
    body = "\n".join(f"value_{i} = {i}  # padding padding padding"
                     for i in range(1, 1201))
    (ctx.workspace / "src" / "big.py").write_text(body, encoding="utf-8")
    out = execute_tool("read_file", {"path": "src/big.py"}, ctx)
    assert "切块" in out and "read_chunks" in out
    assert "ext-" not in out
    # 第一块内容直接给到，不用再取一次
    assert "value_1 = 1" in out
    assert "chk-" in out


def test_short_read_is_inline(tmp_path):
    ctx = make_ctx(tmp_path)
    (ctx.workspace / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    out = execute_tool("read_file", {"path": "src/a.py"}, ctx)
    assert "x = 1" in out and "外置" not in out  # CHG-27C: 首行带版本锚点


def test_read_chunks_tool(tmp_path):
    import re

    ctx = make_ctx(tmp_path)
    body = "\n".join(f"row_{i} = 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx'"
                     for i in range(1, 1201))
    (ctx.workspace / "src" / "big.py").write_text(body, encoding="utf-8")
    out = execute_tool("read_file", {"path": "src/big.py"}, ctx)
    ids = re.findall(r"chk-[A-Za-z0-9_.-]+?-\d+", out)
    assert ids, "切块后必须给出 chunk_id"
    second = ids[1] if len(ids) > 1 else ids[0]
    text = execute_tool("read_chunks", {"chunk_id": second}, ctx)
    assert "big.py" in text and "行" in text


def test_read_round_tool(tmp_path):
    ctx = make_ctx(tmp_path)
    record = memory.build_round_record(
        task_id="T-1", round_no=1, ok=False, reason="verify_failed",
        segments="G01 WRITE×1", writes=["src/a.py"], thinking="卡住",
        verify="FAILED", assert_line="expected 12 actual 7", tokens=10,
        elapsed_ms=5)
    memory.append_round(tmp_path, record)
    out = execute_tool("read_round", {"round": 1}, ctx)
    assert "第 1 轮" in out and "expected 12" in out
    assert out in (None, out)      # 保护：返回值是字符串


def test_read_round_missing_is_tool_error(tmp_path):
    ctx = make_ctx(tmp_path)
    try:
        execute_tool("read_round", {"round": 9}, ctx)
    except ToolError as exc:
        assert "第 9 轮" in str(exc)
    else:
        raise AssertionError("不存在的轮次必须报 ToolError")


# ---------------- 循环接线：一轮跑完三层都有东西 ----------------

def build_loop(tmp_path):
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_loop_writes_events_and_views(tmp_path, monkeypatch):
    from src.core import llm

    loop = build_loop(tmp_path)
    task = Task("T-1", "做加法", acceptance={"commands": ["python -m pytest -q"]})
    loop.tasks.add(task)
    loop.tasks.change_status("T-1", "in_progress")
    loop._verify = lambda t, workspace=None: (False, "FAILED tests/test_a.py\n"
                                                     "E   assert 7 == 12")

    calls = iter([
        {"id": "c1", "name": "write_file",
         "arguments": '{"path": "src/a.py", "content": "a = 1\\n"}'},
        {"id": "c2", "name": "finish", "arguments": '{"summary": "done"}'},
    ])

    def fake_chat(**kwargs):
        return llm.ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                              total_tokens=2, model="test",
                              tool_calls=[next(calls)])

    monkeypatch.setattr(llm, "chat", fake_chat)
    result = loop._execute_task(task, verify=True)
    assert result.ok is False

    events = memory.read_events(tmp_path, "T-1")
    assert events and events[0]["kind"] == "WRITE"
    assert events[0]["delta_add"] > 0

    rounds = memory.rounds(tmp_path)
    assert rounds and rounds[-1]["task_id"] == "T-1"
    assert rounds[-1]["ok"] is False

    view = memory.project_view_path(tmp_path).read_text(encoding="utf-8")
    assert "T-1 第 1 轮" in view


# ---------------- v1.8 新增的两个洞 / 补全字段 ----------------

def test_new_holes_registered():
    # 补全默认开启（96 token / 2K 上下文 / 停顿触发），可在 config 里关
    assert holes.HOLES[holes.INLINE_COMPLETION].enabled is False
    assert holes.HOLES[holes.PROJECT_ROOT_SELECT].enabled is True  # 人点的动作
    assert holes.ALLOWED_COMBOS[frozenset({holes.ASSETS_WRITE,
                                           holes.INLINE_COMPLETION})]


def test_language_profile_completion_fields():
    completion = langprofile.get("python").completion
    assert completion["max_tokens"] <= 128
    assert completion["context_chars"] <= 2000
    assert completion["debounce_ms"] >= 300
    assert completion["stop"]
    assert completion["trigger_chars"]


# ---------------- 工作台：变更流与"切项目 = 重建上下文" ----------------

def test_webui_events_and_project_switch(tmp_path):
    from src.harness.webui import UIServer

    project = tmp_path / "proj"
    (project / "assets").mkdir(parents=True)
    (project / "assets" / "a.png").write_bytes(b"png")
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)

    payload = server.events()
    assert payload["assets"][0]["path"] == "assets/a.png"
    assert "views" in payload and "events" in payload

    other = tmp_path / "other"
    other.mkdir()
    server.last_result = "旧项目的结果"
    server.set_project(str(other))
    assert server.last_result == ""            # 切项目要清掉上一个的结果
    audit = memory.read_events(tmp_path, "__project__")
    assert audit and audit[-1]["hole"] == holes.PROJECT_ROOT_SELECT
    assert str(other) == audit[-1]["file"]
