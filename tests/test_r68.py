"""R68：通用深色/浅色 + 锻匠主题。"""
from src.harness.webui_page import PAGE


def test_page_has_generic_and_craft_themes():
    for anchor in ("themeGallery", 'value="dark"', 'value="light"', 'value="forge"',
                   'data-theme="dark"', 'data-theme="light"'):
        assert anchor in PAGE, anchor
    assert "通用" in PAGE and "锻匠主题" in PAGE


def test_standard_themes_are_neutral():
    assert "#60a5fa" in PAGE   # 深色普通主题用蓝，不用熔金橙
    assert "#2563eb" in PAGE   # 浅色普通主题
