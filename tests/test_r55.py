"""R55：写权限回归——前端目录可写，内部状态不可写。"""
import pytest

from src.core.tools import ToolContext, ToolError, execute_tool


def _ctx(tmp_path, role):
    return ToolContext(workspace=tmp_path, role=role,
                       audit_path=tmp_path / "audit.jsonl")


def test_coder_can_write_frontend_files(tmp_path):
    ctx = _ctx(tmp_path, "Coder")
    execute_tool("write_file", {"path": "js/core.js", "content": "x"}, ctx)
    execute_tool("write_file", {"path": "index.html", "content": "<p>x</p>"}, ctx)
    assert (tmp_path / "js" / "core.js").is_file()
    assert (tmp_path / "index.html").is_file()


def test_planner_cannot_write_harness_state(tmp_path):
    ctx = _ctx(tmp_path, "Planner")
    with pytest.raises(ToolError, match="内部状态"):
        execute_tool("write_file", {"path": ".harness/tasks.json", "content": "{}"}, ctx)


def test_single_cannot_write_harness_state(tmp_path):
    ctx = _ctx(tmp_path, "single")
    with pytest.raises(ToolError, match="内部状态"):
        execute_tool("write_file", {"path": ".harness/tasks.json", "content": "x"}, ctx)
