"""R50：CHG-27F——高亮按 viewport，不再因大文件整体关掉。"""
from pathlib import Path


def test_large_file_keeps_viewport_highlighting():
    root = Path(__file__).resolve().parents[1]
    page = (root / "src" / "harness" / "webui_page.py").read_text(encoding="utf-8")
    assert "function renderEditor(){if(!cm)return;setEditorMode();" in page
    assert "largeDoc){cm.setOption('mode',null)}" not in page
    assert "高亮只算可视区" in page
