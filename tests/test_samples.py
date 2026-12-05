"""样例作品与「半件作品」入口。"""
import pytest

from src.harness import samples
from src.harness.webui_page import PAGE


def test_sample_snake_is_listed():
    items = samples.listing()
    assert any(item["id"] == "sample_snake" for item in items)
    snake = next(item for item in items if item["id"] == "sample_snake")
    assert snake["publisher"] == "official"
    assert snake["replay"], "样例必须带生长回放"
    assert snake["edit_hint"]


def test_sample_html_served():
    body, content_type = samples.file("sample_snake", "index.html")
    assert "text/html" in content_type
    assert b"canvas" in body


def test_sample_traversal_blocked():
    with pytest.raises(ValueError):
        samples.file("sample_snake", "../sample.json")
    with pytest.raises(ValueError):
        samples.file("../sample_snake", "index.html")
    with pytest.raises(ValueError):
        samples.file("sample_snake", "index.exe")


def test_page_has_first_minute_and_half_work():
    for anchor in ("样例作品", "loadSamples", "openSample", "showSampleReplay",
                   "useSampleHint", "半件作品", "retellTask", "showReplay"):
        assert anchor in PAGE, anchor
