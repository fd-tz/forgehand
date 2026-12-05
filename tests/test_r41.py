"""R41：大文件编辑（提高上限 + 大文件模式）。"""
from src.core import config as cfgmod
from src.harness import webui
from src.harness.webui import UIServer


def _server(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    return UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)


def test_editor_reads_600kb_file(tmp_path):
    server = _server(tmp_path)
    target = tmp_path / "proj" / "big.txt"
    target.write_text("x" * 600_000, encoding="utf-8")
    content = server.read_file("big.txt")
    assert len(content) == 600_000


def test_read_limit_raised_to_16mb(tmp_path):
    assert webui.MAX_READ >= 16 * 1024 * 1024
    assert webui.MAX_WRITE >= 16 * 1024 * 1024


def test_page_has_large_file_mode():
    from src.harness.webui_page import PAGE

    assert "largeDoc" in PAGE and "大文件模式" in PAGE
    assert "info.large" in PAGE
