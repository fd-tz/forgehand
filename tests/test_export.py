"""成果导出测试。

覆盖三件事：
    1. 复制而非移动 —— 工作区导出后必须还在（隔离边界不能破）
    2. 跳过该跳过的目录 —— .git / __pycache__ 不能进展示区
    3. 失败降级 —— 导出失败不能让已完成任务看起来像失败了
"""
import sys
from pathlib import Path

import pytest

from src.core import export


def build_workspace(tmp_path):
    """造一个像样的工作区：src/ + tests/ + 该跳过的目录。"""
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True)
    (ws / "tests").mkdir(parents=True)
    (ws / "src" / "snake.py").write_text("class Snake: pass\n", encoding="utf-8")
    (ws / "tests" / "test_snake.py").write_text("def test_x(): assert True\n", encoding="utf-8")
    # 这些不该被导出
    (ws / "__pycache__").mkdir()
    (ws / "__pycache__" / "junk.pyc").write_text("x", encoding="utf-8")
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("x", encoding="utf-8")
    (ws / ".pytest_cache").mkdir()
    (ws / ".pytest_cache" / "CACHEDIR.TAG").write_text("x", encoding="utf-8")
    (ws / ".ruff_cache").mkdir()
    (ws / ".ruff_cache" / "cache").write_text("x", encoding="utf-8")
    return ws


def test_export_copies_without_touching_workspace(tmp_path):
    """导出必须是复制：工作区要原封不动留在隔离目录里。

    如果是移动，沙箱的路径白名单就形同虚设了 —— 工作是白做了。
    """
    ws = build_workspace(tmp_path)
    desktop = tmp_path / "Desktop"
    desktop.mkdir()

    result = export.export_to_desktop(ws, "T-001", "做一个贪吃蛇", str(desktop))
    assert result.ok, result.message
    assert result.file_count == 2

    # 工作区仍在，且内容没变
    assert (ws / "src" / "snake.py").read_text(encoding="utf-8") == "class Snake: pass\n"


def test_export_skips_junk_dirs(tmp_path):
    """.git / __pycache__ 不能进桌面展示区。"""
    ws = build_workspace(tmp_path)
    desktop = tmp_path / "Desktop"
    desktop.mkdir()

    result = export.export_to_desktop(ws, "T-001", "做一个贪吃蛇", str(desktop))
    assert result.ok
    target = tmp_path / "Desktop" / "FORGEHAND_成果" / "T-001-做一个贪吃蛇"
    assert (target / "src" / "snake.py").is_file()
    assert not (target / "__pycache__").exists()
    assert not (target / ".git").exists()
    assert not (target / ".pytest_cache").exists()
    assert not (target / ".ruff_cache").exists()


def test_export_writes_readme(tmp_path):
    """README 要说明怎么运行 —— 面向不懂编程的人。"""
    ws = build_workspace(tmp_path)
    desktop = tmp_path / "Desktop"
    desktop.mkdir()

    export.export_to_desktop(ws, "T-001", "做一个贪吃蛇", str(desktop),
                             verify_output="12 passed")
    readme = (tmp_path / "Desktop" / "FORGEHAND_成果" / "T-001-做一个贪吃蛇"
              / "README.md").read_text(encoding="utf-8")
    assert "pytest" in readme
    assert "12 passed" in readme
    assert "只读副本" in readme


def test_export_sanitizes_title_for_windows(tmp_path):
    """Windows 文件名不允许 \\ / : * ? " < > |，标题里有就要清掉。

    不清会在 Windows 上直接抛 OSError，任务明明成功了却导出失败。
    """
    ws = build_workspace(tmp_path)
    desktop = tmp_path / "Desktop"
    desktop.mkdir()

    result = export.export_to_desktop(ws, "T-002", "a/b:c*d?e", str(desktop))
    assert result.ok, result.message
    folder = Path(result.target).name
    for bad in '\\/:*?"<>|&%^':
        assert bad not in folder, f"文件夹名仍含非法字符 {bad!r}: {folder}"
    assert folder.startswith("T-002")


def test_export_failure_returns_not_ok(tmp_path):
    """导出失败要返回 ok=False 而不是抛异常 —— 不能让已完成任务看起来失败。"""
    result = export.export_to_desktop(tmp_path / "不存在", "T-001", "x", str(tmp_path))
    assert result.ok is False
    assert result.message


def test_export_empty_workspace_is_not_ok(tmp_path):
    """空工作区不该在桌面留一个空目录。"""
    ws = tmp_path / "ws"
    ws.mkdir()
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    result = export.export_to_desktop(ws, "T-001", "x", str(desktop))
    assert result.ok is False
    assert not (desktop / "FORGEHAND_成果").exists()


def test_detect_desktop_never_crashes():
    """桌面探测在任何平台都不能抛异常；探测不到就返回 None，交给用户配置。"""
    got = export.detect_desktop()
    assert got is None or isinstance(got, str) or hasattr(got, "is_dir")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 桌面探测路径")
def test_detect_desktop_on_windows():
    """Windows 上应能探测到真实桌面（含 OneDrive 重定向的情况）。"""
    got = export.detect_desktop()
    assert got is not None, "Windows 上应能探测到桌面"
