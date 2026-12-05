"""结构化日志：单独落盘，可可视化。

与审计日志（tools.py 的 _audit）的分工：
    审计记"哪个工具、什么参数、结果多大" —— 排障用，一行一个工具调用。
    日志记"这一轮发生了什么" —— 复盘用，看的是流程与决策：
    谁在跑、跑到哪一步、花了多少、为什么停。

用户要"日志可视化"，所以除了 JSONL 还要能出人能看的东西：
    1. `summary()` 给出终端摘要（时间线 + 统计）；
    2. `render_html()` 出一份单文件 HTML，双击就能看，不依赖任何服务。

为什么不用 logging 模块：
    它输出到 stderr，和终端 UI 混在一起；而且要可视化还得再解析文本。
    JSONL 天然可机读，人读的部分单独渲染。
"""
from __future__ import annotations

import html
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")


@dataclass
class LogEvent:
    """一条日志。"""
    ts: float
    level: str
    stage: str            # 阶段：round / tool / verify / abort / done …
    message: str
    task_id: str = ""
    role: str = ""
    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def time_str(self) -> str:
        return time.strftime("%H:%M:%S", time.localtime(self.ts))


class RunLogger:
    """一次运行的日志收集器。"""

    def __init__(self, directory: Path, level: str = "INFO",
                 enabled: bool = True) -> None:
        self.dir = Path(directory)
        self.enabled = enabled
        self.min_level = LEVELS.index(level) if level in LEVELS else 1
        self.events: list[LogEvent] = []
        self._file = None
        if self.enabled:
            self.dir.mkdir(parents=True, exist_ok=True)
            # 文件名带时间戳：每次运行一个文件，便于按天回溯
            name = time.strftime("%Y%m%d-%H%M%S") + ".jsonl"
            self.path = self.dir / name
            self._file = open(self.path, "a", encoding="utf-8")
        else:
            self.path = self.dir / "（未启用）.jsonl"

    def log(self, level: str, stage: str, message: str,
            task_id: str = "", role: str = "", **data) -> None:
        """记一条。低于配置级别的直接丢掉，不落盘。"""
        if not self.enabled:
            return
        if level not in LEVELS or LEVELS.index(level) < self.min_level:
            return
        event = LogEvent(ts=time.time(), level=level, stage=stage,
                         message=message[:400], task_id=task_id, role=role,
                         data={k: v for k, v in data.items()})
        self.events.append(event)
        if self._file:
            self._file.write(json.dumps(event.to_dict(), ensure_ascii=False) + "\n")
            self._file.flush()

    def info(self, stage: str, message: str, **kw) -> None:
        self.log("INFO", stage, message, **kw)

    def warn(self, stage: str, message: str, **kw) -> None:
        self.log("WARN", stage, message, **kw)

    def error(self, stage: str, message: str, **kw) -> None:
        self.log("ERROR", stage, message, **kw)

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None

    # ---------------- 可读输出 ----------------

    def summary(self) -> str:
        """终端摘要：统计 + 时间线。"""
        if not self.events:
            return "（本次运行没有日志）"
        counts: dict[str, int] = {}
        for event in self.events:
            counts[event.level] = counts.get(event.level, 0) + 1
        head = "  ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        lines = [f"日志 {len(self.events)} 条（{head}）→ {self.path}"]
        # 时间线只列非 DEBUG 的关键节点，避免刷屏
        for event in self.events[-12:]:
            tag = f"[{event.time_str}] {event.level:<5} {event.stage}"
            if event.task_id:
                tag += f" · {event.task_id}"
            if event.role:
                tag += f" ({event.role})"
            lines.append(f"  {tag}: {event.message[:90]}")
        return "\n".join(lines)

    def render_html(self, output: Path | None = None) -> Path:
        """渲染一份单文件 HTML 时间线。

        不用任何前端框架、不引外部资源 —— 双击就能看，离线也能看。
        引 CDN 的话，用户网络一不好就白屏，而日志恰恰是出问题时才看。
        """
        target = output or (self.dir / "timeline.html")
        rows: list[str] = []
        color = {"INFO": "#2563eb", "WARN": "#b45309",
                 "ERROR": "#b91c1c", "DEBUG": "#6b7280"}
        for event in self.events:
            extra = json.dumps(event.data, ensure_ascii=False)
            if len(extra) > 300:
                extra = extra[:300] + "…"
            rows.append(
                f"<tr><td class='ts'>{event.time_str}</td>"
                f"<td class='lv' style='color:{color.get(event.level, '#374151')}'>"
                f"{event.level}</td>"
                f"<td class='st'>{html.escape(event.stage)}</td>"
                f"<td class='tk'>{html.escape(event.task_id)}"
                f"{' · ' + html.escape(event.role) if event.role else ''}</td>"
                f"<td class='msg'>{html.escape(event.message)}"
                f"{'<div class=ex>' + html.escape(extra) + '</div>' if extra != '{}' else ''}"
                f"</td></tr>")

        counts: dict[str, int] = {}
        for event in self.events:
            counts[event.level] = counts.get(event.level, 0) + 1
        stat = " · ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "无"

        target.write_text(f"""<!DOCTYPE html>
<html lang="zh-CN"><meta charset="utf-8">
<title>Forgehand 运行日志</title>
<style>
 body{{font:14px/1.6 -apple-system,"Microsoft YaHei",sans-serif;margin:32px;color:#111;background:#fafafa}}
 h1{{font-size:20px;margin:0 0 4px}}
 .meta{{color:#6b7280;font-size:13px;margin-bottom:20px}}
 table{{border-collapse:collapse;width:100%;background:#fff;box-shadow:0 1px 3px #0001}}
 th{{background:#f3f4f6;text-align:left;padding:8px 10px;font-size:12px;color:#374151}}
 td{{padding:7px 10px;border-top:1px solid #eee;vertical-align:top}}
 .ts{{width:70px;color:#6b7280;font-variant-numeric:tabular-nums}}
 .lv{{width:52px;font-weight:700;font-size:12px}}
 .st{{width:110px;color:#374151}}
 .tk{{width:150px;color:#6b7280;font-size:12px}}
 .ex{{color:#9ca3af;font-size:11px;margin-top:3px;word-break:break-all}}
</style>
<h1>Forgehand 运行日志</h1>
<div class="meta">{len(self.events)} 条 · {html.escape(stat)} · 生成于 {time.strftime('%Y-%m-%d %H:%M:%S')}</div>
<table><tr><th>时间</th><th>级别</th><th>阶段</th><th>任务 / 角色</th><th>内容</th></tr>
{''.join(rows) or '<tr><td colspan=5>本次运行没有日志</td></tr>'}
</table></html>""", encoding="utf-8")
        return target

    def cleanup(self, max_days: int = 14) -> int:
        """清理过期日志。返回删除的文件数。"""
        if max_days <= 0 or not self.dir.is_dir():
            return 0
        cutoff = time.time() - max_days * 86400
        removed = 0
        for path in self.dir.glob("*.jsonl"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                continue
        return removed
