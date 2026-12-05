"""过程展示：让执行过程可见，而不是只给"开始/收尾"两行。

为什么需要：
    一次任务要跑十几步工具调用、耗时几十秒。中间只有"开始执行"一行的话，
    用户无法判断它是卡住了、在跑测试、还是在空转 —— 这正是最容易让人
    以为"程序死了"的场景。过程可见既是体验问题，也是排障依据。

刻意不用 ANSI 转义与光标控制：
    Windows 控制台对转义序列支持不稳定（旧版需要 SetConsoleMode），
    输出重定向到文件时还会留下一堆乱码。纯顺序打印在任何终端都一致。
"""
from __future__ import annotations

import time
from typing import Any


def brief(value: Any, limit: int = 90) -> str:
    """把任意值压成一行可读短串。参数与结果都可能很长，全打会刷屏。"""
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    text = " ".join(text.split())          # 压掉换行与多余空白
    return text if len(text) <= limit else text[:limit] + "…"


def args_brief(args: dict | None, limit: int = 80) -> str:
    """参数摘要。只挑最有信息量的键，值截断。"""
    if not args:
        return ""
    preferred = ("path", "command", "query", "url", "content", "summary")
    parts: list[str] = []
    for key in preferred:
        if key in args:
            value = args[key]
            # content 往往几十行，给它更短的额度
            cap = 40 if key == "content" else limit
            parts.append(f"{key}={brief(value, cap)}")
    if not parts:
        parts = [f"{k}={brief(v, 30)}" for k, v in list(args.items())[:3]]
    return "  ".join(parts)[:limit + 40]


class ProgressRenderer:
    """把执行过程按顺序打印出来。任何异常都不该中断主流程。"""

    def __init__(self, verbose: bool = True, show_thinking: bool = True) -> None:
        self.verbose = verbose
        self.show_thinking = show_thinking
        self.step = 0
        self.started = time.time()

    # ---------- 基础输出 ----------

    def _say(self, text: str) -> None:
        if self.verbose:
            print(text, flush=True)   # flush：长任务里不刷缓冲就看不到实时进度

    def line(self, text: str) -> None:
        self._say(f"  {text}")

    # ---------- 事件 ----------

    def start(self, task_id: str, title: str, role: str = "") -> None:
        self.step = 0
        self.started = time.time()
        tag = f" ({role})" if role else ""
        self._say(f"\n  ▶ {task_id}{tag} · {brief(title, 60)}")

    def thinking(self, text: str) -> None:
        """模型给出的文字（非工具调用时）。"""
        if self.show_thinking and text.strip():
            self.line(f"思考 │ {brief(text, 110)}")

    def tool_call(self, name: str, args: dict | None) -> None:
        self.step += 1
        detail = args_brief(args)
        self.line(f"步骤 {self.step} │ {name}"
                  + (f"  {detail}" if detail else ""))

    def tool_result(self, name: str, output: str, elapsed_ms: int = 0,
                    failed: bool = False) -> None:
        mark = "失败" if failed else "完成"
        tail = f" · {elapsed_ms}ms" if elapsed_ms else ""
        # 空输出要明说，否则那一行只剩"完成 │"，看着像展示器出了 bug
        text = brief(output, 100) if (output or "").strip() else "（无输出）"
        self.line(f"{mark} │ {text}{tail}")

    def verify(self, command: str) -> None:
        self.line(f"验收 │ $ {brief(command, 80)}")

    def verify_done(self, ok: bool, output: str) -> None:
        mark = "通过" if ok else "未过"
        # 成功时只给最后几行摘要；失败时给多一点，因为要看错在哪
        limit = 200 if ok else 400
        tail = brief(output.strip().splitlines()[-1] if output.strip() else "", limit)
        self.line(f"验收 │ {mark}"
                  + (f"  {tail}" if tail else ""))

    def review(self, index: int, total: int, coverage: str = "") -> None:
        extra = f" coverage={coverage}" if coverage else ""
        self.line(f"审查 │ 第 {index}/{total} 片{extra}")

    def review_done(self, approved: bool, coverage: str, findings: int) -> None:
        mark = "放行" if approved else "不放行"
        self.line(f"审查 │ {mark} coverage={coverage} · {findings} 条意见")

    def budget(self, used: int, limit: int, cost: float, warn: str = "") -> None:
        pct = (used / limit * 100) if limit else 0
        self.line(f"用量 │ {used}/{limit} token ({pct:.0f}%) · ≈¥{cost:.3f}")
        if warn:
            self.line(f"警告 │ {brief(warn, 110)}")

    def end(self, ok: bool, summary: str, tokens: int = 0, cost: float = 0.0,
            seconds: float = 0.0) -> None:
        mark = "完成" if ok else "未完成"
        tail = f" · {tokens} token · ≈¥{cost:.3f}" if tokens else ""
        if seconds:
            tail += f" · {seconds:.1f}s"
        self._say(f"  ■ {mark}{tail}")
        if summary.strip():
            self.line(f"摘要 │ {brief(summary, 120)}")

    def note(self, text: str) -> None:
        self.line(f"提示 │ {brief(text, 110)}")

    @property
    def elapsed(self) -> float:
        return time.time() - self.started
