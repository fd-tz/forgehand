"""执行结果的数据结构。

单独成文件的原因很实际：orchestrator 需要构造 RoundResult，而 loop 需要
用 orchestrator 的 mixin —— 放在 loop 里就形成循环导入。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class RoundResult:
    """一轮执行的结果。ok 为 True 表示验收命令通过。"""
    task_id: str
    ok: bool
    summary: str
    rounds_used: int
    tokens_used: int
    aborted: dict[str, Any] | None = None
    verify_output: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"task_id": self.task_id, "ok": self.ok, "summary": self.summary,
                "rounds_used": self.rounds_used, "tokens_used": self.tokens_used,
                "aborted": self.aborted, "verify_output": self.verify_output[:800]}
