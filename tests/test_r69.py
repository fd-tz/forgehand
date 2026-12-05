"""R69：AI 大项目检索工具。"""
from types import SimpleNamespace

from src.core import tools


def test_search_project_tool(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("def load_config():\n    return 1\n",
                                           encoding="utf-8")
    ctx = SimpleNamespace(workspace=tmp_path)
    out = tools.tool_search_project(ctx, {"query": "load_config"})
    assert "src/a.py:1" in out
    assert "def load_config" in out


def test_search_tool_is_registered():
    assert "search_project" in tools.CORE_TOOL_NAMES
    assert "search_project" in tools.REGISTRY
    names = [t["function"]["name"] for t in tools.CORE_TOOLS]
    assert "search_project" in names
