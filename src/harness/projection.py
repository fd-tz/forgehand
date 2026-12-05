"""链尾投影（PLG-01）：同一份成品数据 → 屏幕 / A4 打印 / 数字屏三种视图。

只读成品，不改工作区；三种视图共享同一份正文与元数据，改一处三份一起变。
"""
from __future__ import annotations

import html
from pathlib import Path

CSS = """
:root{color-scheme:light dark}
body{font:16px/1.7 "Microsoft YaHei",system-ui;margin:0;padding:28px;max-width:900px}
h1{font-size:24px}.meta{color:#667085;font-size:12px;margin-bottom:18px}
pre{white-space:pre-wrap;word-break:break-word;font:inherit}
@media print{body{padding:0;max-width:none;font-size:12pt}
 @page{size:A4;margin:18mm}}
"""


def _read_text(workspace: Path) -> tuple[str, str]:
    for suffix in (".md", ".txt", ".html"):
        for path in sorted(workspace.rglob(f"*{suffix}")):
            if path.name.lower().startswith("readme"):
                continue
            try:
                return path.read_text(encoding="utf-8", errors="replace"), path.name
            except OSError:
                continue
    return "", ""


def _document(title: str, body: str, extra_css: str = "") -> str:
    return ("<!DOCTYPE html><html lang=\"zh-CN\"><meta charset=\"utf-8\">"
            f"<title>{html.escape(title)}</title><style>{CSS}{extra_css}</style>"
            f"<body>{body}</body></html>")


def build(workspace: Path, title: str, base_url: str = "") -> dict:
    import re

    text, source = _read_text(Path(workspace))
    heading = f"<h1>{html.escape(title)}</h1>"
    meta = f"<div class=\"meta\">来源：{html.escape(source or '（无成品）')}</div>"
    if source.lower().endswith(".html"):
        page = text
        if base_url:
            if re.search(r"<head[^>]*>", page, re.I):
                page = re.sub(r"(<head[^>]*>)",
                              lambda m: m.group(1) + f'<base href="{html.escape(base_url)}">',
                              page, count=1, flags=re.I)
            else:
                page = f'<base href="{html.escape(base_url)}">' + page
        body = page  # 成品 HTML 直接渲染，不转义成源码
    else:
        body = heading + meta + f"<pre>{html.escape(text)}</pre>"
    screen = _document(title, body)
    print_view = _document(title, body, "body{background:#fff;color:#111}")
    plain = text
    if source.lower().endswith(".html"):
        plain = re.sub(r"<style[\s\S]*?</style>", " ", plain, flags=re.I)
        plain = re.sub(r"<script[\s\S]*?</script>", " ", plain, flags=re.I)
        plain = re.sub(r"<[^>]+>", " ", plain)
    lines = [line for line in plain.splitlines() if line.strip()]
    summary = (f"{title}\n" + "\n".join(lines[:6]) + "\n…（数字屏摘要，共 "
               f"{len(lines)} 行）")
    return {"source": source, "views": {
        "screen": screen,
        "print": print_view,
        "board": summary,
    }}
