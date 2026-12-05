"""长文件诊断前的「相关代码抽取」。

整篇 2 万行发过去会被截断；按以下优先级取最相关片段，控制在预算内：
1. 当前光标/诊断行附近 ±80 行；
2. 包含该行的 def/class 块（向上找最近的定义，向下取到缩进结束）；
3. 文件头部 imports/前 30 行；
4. 仍不足时补文件首尾。
返回文本带行号标注，前端可见「已抽取第 a-b 行」。
"""
from __future__ import annotations

MAX_CHARS = 12000
WINDOW = 80


def _block_bounds(lines: list[str], line: int) -> tuple[int, int]:
    """包含 1-based line 的 def/class 块范围（0-based，闭开区间）。"""
    index = max(0, min(len(lines) - 1, line - 1))
    start = index
    for probe in range(index, max(-1, index - 400), -1):
        text = lines[probe]
        stripped = text.lstrip()
        if (stripped.startswith("def ") or stripped.startswith("class ")
                or stripped.startswith("async def ")):
            start = probe
            break
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = len(lines)
    for probe in range(start + 1, len(lines)):
        text = lines[probe]
        if not text.strip():
            continue
        current = len(text) - len(text.lstrip())
        if current <= indent:
            end = probe
            break
    return start, end


def extract(content: str, line: int = 0, limit: int = MAX_CHARS) -> tuple[str, int, int]:
    """返回 (带行号的片段, 起始行, 结束行)；文件不长则原样返回 (1, N)。"""
    text = str(content or "")
    lines = text.splitlines()
    total = len(lines)
    if len(text) <= limit:
        return text, 1, total
    picked: list[int] = []
    if line > 0:
        start = max(0, line - 1 - WINDOW)
        picked.extend(range(start, min(total, line - 1 + WINDOW)))
        bstart, bend = _block_bounds(lines, line)
        picked.extend(range(bstart, min(total, bend)))
    else:
        bstart = 0
        bend = min(total, 60)
    picked = sorted(set(picked))
    head = list(range(0, min(total, 30)))
    merged = sorted(set(head) | set(picked))
    # 先按行号取，再按字符预算裁剪；优先保留光标附近。
    chosen: list[int] = []
    used = 0
    for index in merged:
        size = len(lines[index]) + 8
        if used + size > limit:
            continue
        chosen.append(index)
        used += size
    if not chosen:
        chosen = list(range(0, min(total, 20)))
    blocks: list[str] = []
    previous = -2
    for index in chosen:
        if index != previous + 1:
            blocks.append(f"…（省略 {index - previous - 1 if previous >= 0 else index} 行）")
        blocks.append(f"{index + 1:>5} | {lines[index]}")
        previous = index
    return "\n".join(blocks), chosen[0] + 1, chosen[-1] + 1
