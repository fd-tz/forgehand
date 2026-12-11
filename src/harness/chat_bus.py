"""群聊消息总线：有界历史 + 摘要，不把全部聊天塞给模型。

第一版只做内存模型；真正的群聊调度由后续 TurnScheduler 接入。
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import time


@dataclass
class ChatMessage:
    role: str
    text: str
    created_at: float = field(default_factory=time.time)
    kind: str = "chat"


class ChatBus:
    def __init__(self, keep_recent: int = 5, summary_chars: int = 1200) -> None:
        self.keep_recent = max(1, int(keep_recent))
        self.summary_chars = max(200, int(summary_chars))
        self._recent: deque[ChatMessage] = deque(maxlen=self.keep_recent)
        self._summary: list[str] = []

    def append(self, role: str, text: str, kind: str = "chat") -> ChatMessage:
        msg = ChatMessage(str(role), str(text)[:8000], kind=kind)
        if len(self._recent) == self.keep_recent:
            old = self._recent[0]
            self._summary.append(f"{old.role}: {old.text[:160]}")
            if len(self._summary) > 40:
                self._summary = self._summary[-40:]
        self._recent.append(msg)
        return msg

    def recent(self) -> list[ChatMessage]:
        return list(self._recent)

    def summary(self) -> str:
        return "\n".join(self._summary)[-self.summary_chars:]

    def context(self) -> str:
        """给模型的上下文：一句摘要 + 最近 N 条，绝不拼接全历史。"""
        head = self.summary()
        rows = [f"{m.role}: {m.text}" for m in self._recent]
        return ("【较早对话摘要】\n" + head + "\n" if head else "") + \
               "【最近对话】\n" + "\n".join(rows)
