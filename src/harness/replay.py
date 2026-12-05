"""回放：把同一份 append-only 事件流投影成「它是怎么被造出来的」。

不新开机制：只读 `.harness` 事件与轮次记忆，给 UI 一个可翻的时间线。
tag：`[core-step]` 主体步骤；`[plugin]` 留给补全/投影等链外事件（PLG-01/02 在写）。
"""
from __future__ import annotations

from pathlib import Path

from ..core import memory
from . import plugin_events


def build(root: Path, task_id: str) -> dict:
    tid = str(task_id or "")
    events = memory.read_events(root, tid, 0) if tid else []
    steps: list[dict] = []
    for item in events[-400:]:
        stage = str(item.get("stage") or "")
        if stage not in ("tool_call", "tool_result", "judge", "round_end",
                         "note", "warn"):
            continue
        data = item.get("data") or {}
        file = str(data.get("file") or "")
        tag = "[plugin]" if stage.startswith("plugin") else "[core-step]"
        steps.append({
            "seq": int(item.get("seq") or 0),
            "ts": item.get("ts", 0),
            "tag": tag,
            "stage": stage,
            "message": str(item.get("message") or "")[:200],
            "file": file,
            "delta": f"{int(data.get('delta_add', 0) or 0)}/"
                     f"{int(data.get('delta_del', 0) or 0)}",
            "hash": str(data.get("hash") or "")[:12],
            "dup": bool(data.get("dup", False)),
        })
    raw_rounds = [r for r in memory.rounds(root)
                  if str(r.get("task_id") or "") == tid][-20:]
    rounds = [{**r, "round_no": r.get("round", r.get("round_no", 0)),
               "summary": r.get("summary") or memory.summary_line(r)}
              for r in raw_rounds]
    plugins = []
    for item in plugin_events.recent(root, 0):
        if str(item.get("task_id") or "") not in ("", tid):
            continue
        plugins.append({"seq": 0, "ts": item.get("ts", 0), "tag": "[plugin]",
                        "stage": "plugin", "message": str(item.get("plugin", "")) +
                        " · " + str(item.get("message", "")), "file": "",
                        "delta": "0/0", "hash": "", "dup": False})
    steps.extend(plugins[-30:])
    steps.sort(key=lambda step: float(step.get("ts") or 0))
    return {"task_id": tid, "steps": steps,
            "rounds": list(reversed(rounds)),
            "summary": memory.summary_line(rounds[-1]) if rounds else ""}
