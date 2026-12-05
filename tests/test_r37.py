"""R37：CHG-27C 文件层不变量（版本锚点 / expected_version / 原子写）。"""
import pytest

from src.core.tools import ToolContext, ToolError, tool_apply_patch, tool_read_file, tool_write_file


def _ctx(tmp_path):
    return ToolContext(workspace=tmp_path, role="single",
                       allowed_write_paths=["src/"], externalize_threshold=2000)


def test_read_returns_version_anchor(tmp_path):
    (tmp_path / "src").mkdir()
    ctx = _ctx(tmp_path)
    tool_write_file(ctx, {"path": "src/a.py", "content": "print(1)\n"})
    out = tool_read_file(ctx, {"path": "src/a.py"})
    assert out.startswith("【版本 ")
    version = out.split("【版本 ", 1)[1].split("】", 1)[0]
    assert len(version) == 12
    assert "print(1)" in out


def test_write_expected_version_mismatch_rejects_with_latest(tmp_path):
    (tmp_path / "src").mkdir()
    ctx = _ctx(tmp_path)
    tool_write_file(ctx, {"path": "src/a.py", "content": "v1\n"})
    out = tool_read_file(ctx, {"path": "src/a.py"})
    version = out.split("【版本 ", 1)[1].split("】", 1)[0]
    tool_write_file(ctx, {"path": "src/a.py", "content": "v2\n",
                          "expected_version": version})
    with pytest.raises(ToolError, match="版本冲突"):
        tool_write_file(ctx, {"path": "src/a.py", "content": "v3\n",
                              "expected_version": version})
    assert (tmp_path / "src" / "a.py").read_text(encoding="utf-8") == "v2\n"


def test_apply_patch_expected_version_and_atomic(tmp_path):
    (tmp_path / "src").mkdir()
    ctx = _ctx(tmp_path)
    tool_write_file(ctx, {"path": "src/a.py", "content": "x = 1\n"})
    out = tool_read_file(ctx, {"path": "src/a.py"})
    version = out.split("【版本 ", 1)[1].split("】", 1)[0]
    tool_apply_patch(ctx, {"path": "src/a.py", "old_string": "x = 1",
                           "new_string": "x = 2", "expected_version": version})
    assert (tmp_path / "src" / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert not list((tmp_path / "src").glob("*.tmp-atomic"))
    with pytest.raises(ToolError, match="版本冲突"):
        tool_apply_patch(ctx, {"path": "src/a.py", "old_string": "x = 2",
                               "new_string": "x = 3", "expected_version": version})


def test_chg27c_spec_is_recorded():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    text = (root / "docs" / "CHG-27C_口径自检.md").read_text(encoding="utf-8")
    for anchor in ("expected_version", "原子写", "只读并发", "base_url"):
        assert anchor in text, anchor


def test_range_read_then_full_read_still_returns_content(tmp_path):
    (tmp_path / "src").mkdir()
    ctx = _ctx(tmp_path)
    content = "\n".join(f"line{i}" for i in range(1, 21)) + "\n"
    tool_write_file(ctx, {"path": "src/a.py", "content": content})
    sliced = tool_read_file(ctx, {"path": "src/a.py", "start": 5, "end": 8})
    assert "line5" in sliced and "line8" in sliced
    full = tool_read_file(ctx, {"path": "src/a.py"})
    assert "line1" in full and "line20" in full


def test_write_response_and_repeat_read_have_version(tmp_path):
    (tmp_path / "src").mkdir()
    ctx = _ctx(tmp_path)
    out = tool_write_file(ctx, {"path": "src/a.py", "content": "x = 1\n"})
    assert "【版本 " in out
    first = tool_read_file(ctx, {"path": "src/a.py"})
    second = tool_read_file(ctx, {"path": "src/a.py"})
    assert first.startswith("【版本 ") and second.startswith("【版本 ")


def test_atomic_write_failure_cleans_tmp(tmp_path, monkeypatch):
    import os as _os

    (tmp_path / "src").mkdir()
    ctx = _ctx(tmp_path)

    def boom(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr(_os, "replace", boom)
    with pytest.raises(OSError):
        tool_write_file(ctx, {"path": "src/a.py", "content": "x"})
    assert not list((tmp_path / "src").glob("*.tmp-atomic-*"))
