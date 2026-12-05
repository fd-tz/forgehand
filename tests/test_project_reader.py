"""只读项目概览：模块、Agent 工具、CLI 三个入口共用同一份实现。"""
from pathlib import Path

import pytest

from src.core import sandbox
from src.core.project_reader import summarize_project
from src.core.tools import ToolContext, ToolError, execute_tool, tools_for_scenario


def make_project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "README.md").write_text("# Demo\n\n一个演示项目。\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0.1.0"\n', encoding="utf-8")
    (root / "src" / "app.py").write_text(
        "class App:\n"
        "    def run(self):\n"
        "        return 1\n\n"
        "def main():\n"
        "    return App().run()\n", encoding="utf-8")
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("secret", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "x.js").write_text("x", encoding="utf-8")
    return root


# ==================== 模块 ====================

def test_summary_has_structure_keyfiles_and_symbols(tmp_path):
    summary = summarize_project(make_project(tmp_path))
    text = summary.text
    assert summary.files >= 3
    assert "项目概览" in text
    assert "src/app.py" in text
    assert "## README.md" in text
    assert "## pyproject.toml" in text
    assert "class App" in text
    assert "def main" in text
    # 敏感文件与缓存/依赖目录不能出现
    assert "SECRET" not in text
    assert ".env" not in text
    assert "node_modules" not in text


def test_summary_respects_max_chars(tmp_path):
    summary = summarize_project(make_project(tmp_path), max_chars=80)
    assert len(summary.text) <= 120      # 截断提示本身有余量
    assert "已截断" in summary.text


def test_empty_directory_is_reported(tmp_path):
    (tmp_path / "empty").mkdir()
    summary = summarize_project(tmp_path / "empty")
    assert summary.files == 0
    assert "文件 0" in summary.text


def test_missing_path_raises(tmp_path):
    with pytest.raises(ValueError, match="不存在"):
        summarize_project(tmp_path / "nope")
    with pytest.raises(ValueError, match="不是目录"):
        summarize_project(make_project(tmp_path) / "README.md")


# ==================== Agent 工具 ====================

def make_ctx(tmp_path):
    return ToolContext(workspace=tmp_path / "ws", role="single",
                       audit_path=tmp_path / "audit.jsonl")


def test_tool_reads_workspace_without_externalizing(tmp_path):
    ctx = make_ctx(tmp_path)
    (ctx.workspace / "src").mkdir(parents=True)
    (ctx.workspace / "src" / "a.py").write_text("def hello():\n    pass\n",
                                                encoding="utf-8")
    out = execute_tool("read_project", {}, ctx)
    assert "项目概览" in out
    assert "src/a.py" in out
    assert "def hello" in out
    assert "已外置" not in out, "概览是预处理文本，不该再被外置成路径"


def test_tool_blocks_path_escape(tmp_path):
    ctx = make_ctx(tmp_path)
    with pytest.raises(sandbox.SandboxError):
        execute_tool("read_project", {"path": ".."}, ctx)


def test_tool_rejects_file_path(tmp_path):
    ctx = make_ctx(tmp_path)
    (ctx.workspace / "a.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ToolError, match="不是目录"):
        execute_tool("read_project", {"path": "a.txt"}, ctx)


def test_read_project_available_in_all_scenarios():
    for scenario in ("code", "research", "writing"):
        names = {t["function"]["name"]
                 for t in tools_for_scenario(scenario, "single", web_enabled=False)}
        assert "read_project" in names, scenario


# ==================== CLI ====================

def test_cli_read_project_prints_and_returns_zero(tmp_path, capsys):
    from src.main import cmd_read_project

    rc = cmd_read_project(str(make_project(tmp_path)))
    out = capsys.readouterr().out
    assert rc == 0
    assert "项目概览" in out
    assert "src/app.py" in out


def test_cli_read_project_defaults_to_cwd(tmp_path, monkeypatch, capsys):
    """不带路径 = 读当前目录，省掉每次查路径。"""
    from src.main import cmd_read_project

    proj = make_project(tmp_path)
    monkeypatch.chdir(proj)
    rc = cmd_read_project(None)
    out = capsys.readouterr().out
    assert rc == 0
    assert "src/app.py" in out


def test_cli_read_project_missing_path_returns_one(tmp_path, capsys):
    from src.main import cmd_read_project

    rc = cmd_read_project(str(tmp_path / "nope"))
    assert rc == 1
    assert "不存在" in capsys.readouterr().out
