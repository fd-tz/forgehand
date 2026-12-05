"""R64：现代化欢迎页 + 使用说明。"""
from pathlib import Path


def test_page_has_modern_welcome():
    from src.harness.webui_page import PAGE
    for anchor in ("welcomeHero", "welcomeSteps", "focusKey", "标题给用户看",
                   "welcomeGrid", "guideBox", "openGuide", "guideTab"):
        assert anchor in PAGE, anchor


def test_usage_guide_is_current():
    root = Path(__file__).resolve().parents[1]
    text = (root / "packaging" / "使用说明.txt").read_text(encoding="utf-8")
    assert "标题给用户看" not in text  # 旧标题
    assert "标题：给用户看的名字" in text
    assert "继续修改" in text and "⚒️" in text
