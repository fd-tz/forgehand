"""P4 `.agentignore`：默认黑名单与工作区自定义规则。"""
import pytest

from src.core import ignore


def test_default_patterns_block_secrets():
    assert ignore.is_ignored(".env")
    assert ignore.is_ignored("nested/.env.local")
    assert ignore.is_ignored("certs/server.pem")
    assert not ignore.is_ignored("src/main.py")


def test_directory_patterns_match_descendants():
    patterns = ["private/", "*.tmp"]
    assert ignore.is_ignored("private/notes.md", patterns)
    assert ignore.is_ignored("private", patterns)
    assert ignore.is_ignored("a/b/cache.tmp", patterns)
    assert not ignore.is_ignored("src/cache.py", patterns)


def test_tools_honor_workspace_agentignore(tmp_path):
    from src.core.tools import ToolContext, ToolError, tool_list_files, tool_read_file

    (tmp_path / ".agentignore").write_text("private/\n", encoding="utf-8")
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "secret.txt").write_text("x", encoding="utf-8")
    ctx = ToolContext(workspace=tmp_path, role="single",
                      audit_path=tmp_path / "audit.jsonl")
    with pytest.raises(ToolError, match="agentignore"):
        tool_read_file(ctx, {"path": "private/secret.txt"})
    assert "private" not in tool_list_files(ctx, {})


def test_load_reads_workspace_agentignore(tmp_path):
    (tmp_path / ".agentignore").write_text("# comment\nsecret/\n*.log\n",
                                           encoding="utf-8")
    patterns = ignore.load(tmp_path)
    assert "secret/" in patterns and "*.log" in patterns
    assert ignore.is_ignored("secret/a.txt", patterns)
    assert ignore.is_ignored("logs/run.log", patterns)
