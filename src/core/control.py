"""运行中控制：暂停 / 继续 / 追加一句指令。

为什么用文件而不是信号或键盘监听：
    1. Windows 没有 POSIX 信号；curses 在 Windows 的 Python 里通常不可用。
    2. 任务在前台跑，用户可以在另一个终端执行 `forgehand --pause`。
    3. 控制记录落在 .harness/control.json，进程重启后仍能看见，便于排查。

并发说明：这是单用户本地工具，读-改-写不做文件锁；最坏情况是两条控制命令
同时写导致其中一条丢失，重新执行一次即可。为了降低这种概率，写入用
临时文件 + os.replace 原子替换，读方永远看不到半截 JSON。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

CONTROL_REL = Path(".harness") / "control.json"


@dataclass
class ControlState:
    """一次读取得到的控制状态。"""
    paused: bool = False
    stopped: bool = False
    instructions: list[str] = field(default_factory=list)


class ControlChannel:
    """.harness/control.json 的读写封装。"""

    def __init__(self, root: Path) -> None:
        self.path = Path(root) / CONTROL_REL

    def read(self) -> ControlState:
        """读状态；文件不存在 / 损坏时返回默认值，绝不让控制层炸掉主循环。"""
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ControlState()
        if not isinstance(raw, dict):
            return ControlState()
        raw_instructions = raw.get("instructions", [])
        instructions = ([str(x).strip() for x in raw_instructions
                         if str(x).strip()]
                        if isinstance(raw_instructions, list) else [])
        return ControlState(paused=bool(raw.get("paused", False)),
                            stopped=bool(raw.get("stopped", False)),
                            instructions=instructions)

    def _write(self, state: ControlState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"paused": state.paused, "stopped": state.stopped,
                   "instructions": state.instructions}
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        os.replace(temp, self.path)

    def set_paused(self, paused: bool) -> ControlState:
        state = self.read()
        state.paused = paused
        self._write(state)
        return state

    def set_stopped(self, stopped: bool) -> ControlState:
        state = self.read()
        state.stopped = stopped
        self._write(state)
        return state

    def add_instruction(self, text: str) -> ControlState:
        """追加一条指令；空白指令直接忽略。"""
        state = self.read()
        cleaned = text.strip()
        if cleaned:
            state.instructions.append(cleaned)
            self._write(state)
        return state

    def take_instructions(self) -> list[str]:
        """取出并清空待注入的指令。"""
        state = self.read()
        if not state.instructions:
            return []
        instructions, state.instructions = state.instructions, []
        self._write(state)
        return instructions
