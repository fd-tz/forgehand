"""R44：1.5M 总闸拆三条——按行分段读 + 版本锚点 + 光标附近补全。"""
import pytest

from src.core import config as cfgmod
from src.harness import largefile
from src.harness.webui import UIServer


def _server(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    return UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)


def test_segmented_read_has_global_lines_and_version(tmp_path):
    server = _server(tmp_path)
    lines = [f"line {i}\n" for i in range(1, 5001)]
    (tmp_path / "proj" / "big.py").write_text("".join(lines), encoding="utf-8")
    info = largefile.info(server, "big.py")
    assert info["lines"] == 5000 and len(info["version"]) == 12
    first = largefile.window(server, "big.py", 1, 2000, info["version"])
    assert first["start"] == 1 and first["end"] == 2000 and first["has_more"]
    assert first["content"].startswith("line 1\n") and "line 2001" not in first["content"]
    last = largefile.window(server, "big.py", 4001, 0, info["version"])
    assert last["end"] == 5000 and not last["has_more"]


def test_window_rejects_stale_version(tmp_path):
    server = _server(tmp_path)
    (tmp_path / "proj" / "a.py").write_text("x = 1\n", encoding="utf-8")
    info = largefile.info(server, "a.py")
    with pytest.raises(ValueError, match="版本冲突"):
        largefile.window(server, "a.py", 1, 0, "deadbeef0000")
    assert info["version"]


def test_page_uses_filewindow_and_cursor_local_completion():
    from src.harness.webui_page import PAGE

    for anchor in ("/api/fileinfo", "/api/filewindow", "loadLargeFile",
                   "cur.line-400", "scheduleWordCache()"):
        assert anchor in PAGE, anchor
