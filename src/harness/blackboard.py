"""结构化黑板（v1.0 C-07）：角色间传递事实，不靠自由文本互相猜。

三栏固定：
    当前结论   已经确认的事实 / 完成项
    未决问题   卡住的原因、待人工确认的点
    下一步接口 下一位执行者该从哪里接手

只做追加与覆盖单栏，不删除历史；文件仍是人可读的 Markdown。
"""
from __future__ import annotations

import time
from pathlib import Path

SECTIONS = ("当前结论", "未决问题", "下一步接口")
REL_PATH = Path(".harness") / "blackboard.md"


class Blackboard:
    def __init__(self, root: Path) -> None:
        self.path = Path(root) / REL_PATH

    def read(self) -> dict[str, list[str]]:
        data = {name: [] for name in SECTIONS}
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return data
        current = ""
        for line in lines:
            if line.startswith("## "):
                current = line[3:].strip()
                if current not in data:
                    data[current] = []
            elif current and line.strip():
                data[current].append(line.rstrip())
        return data

    def append(self, section: str, line: str) -> None:
        if section not in SECTIONS:
            raise ValueError(f"未知黑板栏位: {section}")
        data = self.read()
        data[section].append(line)
        self._write(data)

    def _write(self, data: dict[str, list[str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        blocks = ["# 黑板 · Forgehand", "",
                  "> 结构化交接：结论 / 未决 / 下一步。只追加，不覆盖历史。", ""]
        for name in SECTIONS:
            blocks.append(f"## {name}")
            blocks.extend(data.get(name) or ["（暂无）"])
            blocks.append("")
        temp = self.path.with_suffix(".tmp")
        temp.write_text("\n".join(blocks), encoding="utf-8")
        temp.replace(self.path)

    def record(self, task, summary: str, ok: bool, aborted: dict | None) -> None:
        """把一轮结果写进三栏。机械生成，不调模型。"""
        stamp = time.strftime("%m-%d %H:%M")
        head = f"- [{stamp}] {task.id} {'done' if ok else 'blocked'}: {summary[:160]}"
        self.append("当前结论", head)
        if ok:
            self.append("下一步接口", f"- {task.id} 已完成，继续下一个待办")
            return
        reason = (aborted or {}).get("reason", "verify_failed")
        self.append("未决问题", f"- {task.id}: {reason} — {summary[:160]}")
        suggestions = (aborted or {}).get("suggestions") or []
        nxt = suggestions[0] if suggestions else "人工确认后决定继续或拆任务"
        self.append("下一步接口", f"- 从 {task.id} 接手：{nxt}")
