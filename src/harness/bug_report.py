"""结构化病历单（CHG-13）：把"验收红了"变成 Coder 能直接照着改的报错。

为什么需要：
    回炉启动信息只有干巴巴的 verify_failed，没有具体错在哪一行。
    Coder 只能凭感觉瞎改，改完又错 —— 模拟里病历单精度是三刀中唯一
    决定「修好轮数」的变量（3 轮内修好 17.9% → 91.2%）。

三条边界：
    1. 按**锚点**提取（AssertionError / FAILED / E 行），不是固定取前 10 行 ——
       头部多几行 fixture 日志就会漏掉真正的报错。
    2. 只追加在**末尾 user 消息**，绝不进 system：system 逐字节稳定是
       91% 前缀命中的来源，塞进去成本 3.00×，追加尾部是 1.46×。
    3. 文案统一「局部修改，不要重写整个文件」—— 整文件写入的单价是 2 倍，
       而且"直接重写"与"不要重写"同时出现会让模型无所适从。
"""
from __future__ import annotations

import re
from pathlib import Path

from ..core import langprofile

# 一行里同时出现这些就算锚点行。顺序有意义：先认断言，再认失败汇总。
FAILED_RE = re.compile(r"^FAILED\s+([^\s:]+)(?:::(\w+))?")
FILE_LINE_RE = re.compile(r"([\w./\\-]+\.py):(\d+)")
ASSERT_RE = re.compile(r"assert\s+(.+?)\s*==\s*(.+?)\s*$")
E_LINE_RE = re.compile(r"^E\s+(.*)$")
ERROR_LINE_RE = re.compile(r"^(\w*Error|AssertionError|Exception)\b")

MAX_ITEMS = 3
MAX_CHARS = 1200


def extract(text: str, max_items: int = MAX_ITEMS) -> list[dict[str, str]]:
    """从验收输出里按锚点提取结构化报错，最多 max_items 条。"""
    lines = [line.rstrip() for line in (text or "").splitlines()]
    items: list[dict[str, str]] = []
    current: dict[str, str] | None = None

    for line in lines:
        failed = FAILED_RE.match(line.strip())
        file_line = FILE_LINE_RE.search(line)
        if failed:
            current = _new_item(items, max_items)
            if current is None:
                break
            current["file"] = failed.group(1).strip()
            if failed.group(2):
                current["test"] = failed.group(2)
        if file_line and current is None:
            current = _new_item(items, max_items)
            if current is None:
                break
        if file_line and current is not None:
            current.setdefault("file", file_line.group(1))
            current.setdefault("line", file_line.group(2))

        if current is None:
            continue
        e_match = E_LINE_RE.match(line.strip())
        payload = e_match.group(1).strip() if e_match else ""
        assert_match = ASSERT_RE.search(payload) if payload else None
        if assert_match:
            current.setdefault("assert", assert_match.group(0).strip())
            # pytest 的输出形如 `assert 实际 == 期望`：左边是跑出来的值。
            current.setdefault("actual", assert_match.group(1).strip())
            current.setdefault("expected", assert_match.group(2).strip())
        if payload and ERROR_LINE_RE.match(payload) and "trace" not in current:
            current["trace"] = payload[:200]

    return [item for item in items if item.get("file") or item.get("test")]


def _new_item(items: list[dict[str, str]], limit: int) -> dict[str, str] | None:
    """开一条新记录；超过上限返回 None（调用方据此停止收集）。"""
    if len(items) >= limit:
        return None
    item: dict[str, str] = {}
    items.append(item)
    return item


def _guess_source(workspace: Path | None, test_file: str) -> str:
    """按测试文件名猜要改的实现文件：test_engine.py → src/…/engine.py。

    只是给一句可执行的建议，不保证存在 —— 猜不到就退回通用措辞。
    """
    if not workspace:
        return ""
    stem = Path(test_file).stem
    if stem.startswith("test_"):
        stem = stem[len("test_"):]
    if not stem:
        return ""
    try:
        for candidate in sorted(Path(workspace).rglob(f"{stem}.py")):
            rel = candidate.relative_to(workspace).as_posix()
            if rel.startswith("src/"):
                return rel
    except OSError:
        return ""
    return ""


def render(items: list[dict[str, str]], workspace: Path | None = None) -> str:
    """渲染成追加在末尾 user 消息里的文本块。"""
    if not items:
        return ""
    blocks = ["[verify_failed · 病历单]"]
    for item in items:
        if item.get("test"):
            blocks.append(f"test: {item['test']}")
        location = item.get("file", "")
        if item.get("line"):
            location += f":{item['line']}"
        if location:
            blocks.append(f"file: {location}")
        if item.get("assert"):
            blocks.append(f"assert: {item['assert']}")
        if item.get("expected"):
            blocks.append(f"expected: {item['expected']}")
        if item.get("actual"):
            blocks.append(f"actual: {item['actual']}")
        if item.get("trace"):
            blocks.append(f"trace: {item['trace']}")
        target = _guess_source(workspace, item.get("file", ""))
        hint = f"，优先改 {target}" if target else ""
        blocks.append(
            f"action: 针对这个具体报错局部修改{hint}；"
            f"用 apply_patch 改出错的那几行，不要重写整个文件")
        blocks.append("")
    text = "\n".join(blocks).strip()
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + "\n…（病历单已截断）"


def headline(verify_output: str) -> str:
    """一行断言摘要：`expected 12 / actual 7`，给轮次视图用。"""
    for item in extract(verify_output or ""):
        parts: list[str] = []
        if item.get("expected"):
            parts.append("expected " + item["expected"])
        if item.get("actual"):
            parts.append("actual " + item["actual"])
        if parts:
            return " ".join(parts)
    return ""


def build(verify_output: str, workspace: Path | None = None) -> str:
    """验收失败 → 病历单文本；没有可提取的报错时返回空串。"""
    anchors = langprofile.get("python").error_anchors
    if verify_output and not any(anchor in verify_output for anchor in anchors):
        # 连锚点都没有，说明不是断言失败（可能是命令写错 / 超时），
        # 这时候硬造一份"病历单"反而误导。
        return ""
    return render(extract(verify_output), workspace)


def record(root: Path, task, verify_output: str, workspace: Path | None = None) -> str:
    """写黑板 + 落盘 + 返回可直接注入末尾 user 的文本。写盘失败不影响任务。"""
    text = build(verify_output, workspace)
    if not text:
        return ""
    _save(root, task.id, text)
    try:
        from .blackboard import Blackboard
        board = Blackboard(root)
        for line in text.splitlines():
            if line.strip():
                board.append("未决问题", f"- {task.id} {line}")
    except OSError:
        pass
    return text


def _report_path(root: Path, task_id: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_"
                   for ch in task_id) or "task"
    return Path(root) / ".harness" / "bug_reports" / f"{safe}.md"


def _save(root: Path, task_id: str, text: str) -> None:
    try:
        path = _report_path(root, task_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
    except OSError:
        pass


def load(root: Path, task_id: str) -> str:
    """读回上一次落盘的病历单（进程重启后续跑也能拿到）。"""
    try:
        return _report_path(root, task_id).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def clear(root: Path, task_id: str) -> None:
    """任务通过后清掉旧病历单，避免下一轮还带着早已修好的报错。"""
    try:
        _report_path(root, task_id).unlink()
    except OSError:
        pass
