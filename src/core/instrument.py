"""tool_call 埋点（CHG-14）：每条工具调用记一行，护栏才有数据源。

为什么单独成模块：
    timeline 里此前有 1562 条 llm_call、0 条 tool_call —— 分组护栏、
    段序列、有效写入判据全都没有可观测对象。埋点不是新架构，只是把
    已有的事实（工具名 / 类别 / 路径 / 增删行数 / 是否重复读）记下来。

两个口径，别混：
    effective_write = (delta.add > 0) or (delta.del > 0)
        —— 空内容写入（+0 -0）不算有效写入，否则能靠空写"刷换挡"。
    dup = 本轮同内容已读过（step_cache 命中）
        —— 重复读不占额度，也不该在变更流里刷屏。
"""
from __future__ import annotations

from typing import Any

# 事件里 delta 的展示宽度固定，日志按列对齐才好扫。
_EMPTY = "-"


def delta_of(meta: dict[str, Any]) -> tuple[int, int]:
    """从元数据取 (新增字符数, 删除字符数)。缺省按 0 处理。"""
    add = int(meta.get("delta_add", 0) or 0)
    delete = int(meta.get("delta_del", 0) or 0)
    return max(0, add), max(0, delete)


def effective_write(meta: dict[str, Any]) -> bool:
    """有效写入判据：+N>0 或 -M>0。空写入（+0 -0）不算。"""
    add, delete = delta_of(meta)
    return add > 0 or delete > 0


def format_event(meta: dict[str, Any]) -> str:
    """一行可读的 tool_call 事件，与施工单里的形状一致。"""
    add, delete = delta_of(meta)
    fields = [
        f"kind={meta.get('kind', _EMPTY)}",
        f"tool={meta.get('tool', _EMPTY)}",
        f"hole={meta.get('hole') or _EMPTY}",
        f"file={meta.get('file') or _EMPTY}",
        f"delta=+{add}-{delete}",
        f"dup={'true' if meta.get('dup') else 'false'}",
        f"effective={'true' if effective_write(meta) else 'false'}",
    ]
    head = "tool_call | ERROR | " if meta.get("failed") else "tool_call | "
    line = head + " | ".join(fields)
    intent = str(meta.get("intent") or "").strip()
    if intent:
        line += " | intent=" + (intent[:60] + "…" if len(intent) > 60 else intent)
    return line


def event_data(meta: dict[str, Any]) -> dict[str, Any]:
    """落 JSONL 的结构化字段（不含长文本）。"""
    add, delete = delta_of(meta)
    return {
        "kind": meta.get("kind", ""),
        "tool": meta.get("tool", ""),
        "hole": meta.get("hole") or "",
        "file": meta.get("file") or "",
        "delta_add": add,
        "delta_del": delete,
        "dup": bool(meta.get("dup")),
        "effective": effective_write(meta),
        "hash": meta.get("hash") or "",
        "failed": bool(meta.get("failed")),
        "elapsed_ms": int(meta.get("elapsed_ms", 0) or 0),
        "chars": int(meta.get("chars", 0) or 0),
    }


def is_dup(shortcut: str | None) -> bool:
    """只有"内容已在上文"才算重复读；读不到文件的提示不算（那是 miss）。"""
    return bool(shortcut) and "内容已在上文" in str(shortcut)


def intent_text(args: dict[str, Any]) -> str:
    """把 intent 字段压成一行说明；形状不对就当没给（按静态规则走）。

    坑在这里：如果"形状不对就放行"，模型只要把 intent 写坏就能绕过
    语义核对；所以无效 intent 一律按**缺失**处理，退回静态守卫，
    而不是当成"已解释"。
    """
    intent = (args or {}).get("intent")
    if not isinstance(intent, dict):
        return ""
    pieces: list[str] = []
    for key in ("change", "reason", "target"):
        value = intent.get(key)
        if isinstance(value, str) and value.strip():
            pieces.append(value.strip()[:80])
    return " / ".join(pieces)


def collapse_segments(events: list[dict[str, Any]]) -> str:
    """把一串 tool_call 事件折叠成段序列：`G01 READ×3 → G02 WRITE×1`。

    工作台实时日志用它把"十几行 read_file"折成一行 —— 人要看的是
    换挡节奏，不是每条调用。分组规则与 RoundRhythm 一致：同类连续算一组。
    """
    segments: list[tuple[str, int]] = []
    for event in events:
        kind = str(event.get("kind") or "")
        if not kind:
            continue
        if segments and segments[-1][0] == kind:
            segments[-1] = (kind, segments[-1][1] + 1)
        else:
            segments.append((kind, 1))
    return " → ".join(f"G{index:02d} {kind}×{count}"
                      for index, (kind, count) in enumerate(segments, 1)) or "（尚无工具调用）"
