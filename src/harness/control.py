"""运行中控制：暂停 / 补充指令。被 RalphLoop 继承。

单独拆出来是为了给 loop.py 腾行数：loop 已接近 800 行守卫上限，
而这个能力只依赖 control.json 与过程展示器，和内核对齐但不互相纠缠。
"""
from __future__ import annotations

import time

from ..core.guard import BudgetExceeded


class ControlMixin:
    """在步与步之间检查 .harness/control.json。"""

    def _respect_control(self) -> None:
        """暂停是**协作式**的：只在工具调用结束后生效，不打断正在执行的
        命令或模型请求。这样不会留下半截文件，也不会让 API 调用白花钱。
        """
        state = self.control.read()
        if state.paused:
            self._emit("note", "任务已暂停；在另一个终端执行 `forgehand --continue` 继续。")
            self.logger.info("control", "任务暂停",
                             task_id=getattr(self, "_current_task_id", ""))
            while state.paused:
                time.sleep(self._control_poll_seconds)
                state = self.control.read()
                if state.stopped:
                    self.control.set_stopped(False)
                    raise BudgetExceeded(self.guard.abort("stopped", "用户强制停止"))
            self._emit("note", "收到继续信号，恢复执行。")
        if state.stopped:
            self.control.set_stopped(False)
            raise BudgetExceeded(self.guard.abort("stopped", "用户强制停止"))

        instructions = self.control.take_instructions()
        if not instructions:
            return
        for text in instructions:
            self.history.append({
                "role": "user",
                "content": f"运行中补充指令（优先遵守）：{text}",
            })
            self._emit("note", f"已注入补充指令：{text[:120]}")
            self.logger.info("control", f"注入补充指令: {text[:200]}",
                             task_id=getattr(self, "_current_task_id", ""))
