"""长文件诊断：只抽取相关代码，不整篇截断。"""
from src.harness import code_context


def test_short_content_is_untouched():
    text, start, end = code_context.extract("print(1)\n", 1, 12000)
    assert text == "print(1)\n" and start == 1 and end == 1


def test_long_content_extracts_cursor_block():
    lines = [f"x{i} = {i}" for i in range(2000)]
    lines[500] = "def target():"
    lines[501] = "    return 42"
    text = "\n".join(lines)
    snippet, start, end = code_context.extract(text, 501, limit=4000)
    assert "def target()" in snippet and "return 42" in snippet
    assert len(snippet) <= 4000 + 200
    assert start <= 501 <= end
    assert len(snippet) < len(text) // 2  # 不整篇塞进去


def test_page_sends_cursor_line():
    from src.harness.webui_page import PAGE

    assert "line});" in PAGE
    assert "查找相关代码" in PAGE
