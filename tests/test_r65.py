"""R65：工作台首页 + 元宝主视觉。"""
from src.harness import media


def test_hero_asset_exists_and_readable(tmp_path):
    from pathlib import Path as P
    root = P(__file__).resolve().parents[1]
    body, ctype = media.hero_bytes(root)
    assert body[:8] == b"\x89PNG\r\n\x1a\n"
    assert ctype == "image/png"


def test_page_has_dashboard_home():
    from src.harness.webui_page import PAGE
    for anchor in ("paneHome", "fh-workbench", "/api/hero", "fhRecent", "startTemplate", "refreshHome"):
        assert anchor in PAGE, anchor
