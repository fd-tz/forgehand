"""R66：可展开的执行轨迹。"""
from src.harness import trace


def test_trace_roundtrip(tmp_path):
    trace.record(tmp_path, "T-1", {"step": "tool_result", "tool": "write_file",
                                  "args": {"path": "a.py"}, "output": "ok",
                                  "failed": False})
    rows = trace.load(tmp_path, "T-1")
    assert rows[0]["tool"] == "write_file"
    assert rows[0]["output"] == "ok"


def test_page_has_trace_panel():
    from src.harness.webui_page import PAGE
    for anchor in ("paneTrace", "traceFeed", "refreshTrace", "/api/trace", "执行轨迹", "traceStep"):
        assert anchor in PAGE, anchor
