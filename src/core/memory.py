"""三层记忆（v1.8）：全文日志 + 两级物化视图 + 按需回读。

一句话：**原文永远在盘上，摘要只是可丢弃的视图。**

    .harness/events/<task>.jsonl   append-only 事实来源（唯一，不可变）
    .harness/views/rounds.jsonl    一级视图：一轮一行、几十字，可重算
    .harness/views/project.md      二级视图：全局总结，版本化、有硬上限
    .harness/index.json            一次性索引：seq / 文件指纹 / chunk 位置
    .harness/chunks/<id>.txt       长文件切块（按需回读）

三条硬约束（v1.8 §3）：
    1. 摘要**只从已有结构化事件本地拼**，绝不为写摘要多调一次模型；
    2. 摘要落盘做视图，**绝不回写 messages** —— 回写就多一个改写点，
       孤儿 tool 消息那类断链会换个位置复发；
    3. 全局总结不进 system：system 逐字节稳定才撑住 91% 前缀命中。

compact 在这里获得新身份：它只是另一种视图，不再需要回写历史。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

EVENTS_DIR = Path(".harness") / "events"
VIEWS_DIR = Path(".harness") / "views"
CHUNKS_DIR = Path(".harness") / "chunks"
ROUNDS_PATH = VIEWS_DIR / "rounds.jsonl"
PROJECT_PATH = VIEWS_DIR / "project.md"
INDEX_PATH = Path(".harness") / "index.json"

ROUND_LINE_CHARS = 240        # 一级视图：一行几十字（上限，不是目标）
ROUND_BODY_CHARS = 200        # 回读时喂给模型的正文上限
PROJECT_MAX_SECTIONS = 40     # 二级视图：只留最近 N 段，硬上限
CHUNK_LINES = 300             # 长文件切块粒度（行）
VIEW_HEADER = "<!-- FORGEHAND:VIEW v1 -->"


def _safe(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "._-" else "_"
                   for ch in str(name or "")) or "task"


def _append(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(payload.rstrip("\n") + "\n")


def _read_json(path: Path, default: dict | None = None) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(default or {})
    return data if isinstance(data, dict) else dict(default or {})


def _write_json(path: Path, data: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        temp.replace(path)
    except OSError:
        pass          # 索引写不进去只是没法优化，不能让任务失败


# ---------------- 事实来源：事件日志 ----------------

def events_path(root: Path, task_id: str) -> Path:
    return Path(root) / EVENTS_DIR / f"{_safe(task_id)}.jsonl"


def append_event(root: Path, task_id: str, event: dict[str, Any]) -> dict[str, Any]:
    """追加一条事件；自动补 seq / ts / task_id，返回落盘后的完整事件。"""
    index = _read_json(Path(root) / INDEX_PATH)
    tasks = index.setdefault("tasks", {})
    bucket = tasks.setdefault(_safe(task_id), {})
    seq = int(bucket.get("seq", 0)) + 1
    payload = {"seq": seq, "ts": round(time.time(), 3),
               "task_id": task_id, **{k: v for k, v in event.items()
                                      if k not in ("seq", "ts", "task_id")}}
    _append(events_path(root, task_id),
            json.dumps(payload, ensure_ascii=False))
    bucket["seq"] = seq
    bucket["events"] = str(EVENTS_DIR / f"{_safe(task_id)}.jsonl")
    _write_json(Path(root) / INDEX_PATH, index)
    return payload


def read_events(root: Path, task_id: str, after_seq: int = 0,
                limit: int = 200) -> list[dict[str, Any]]:
    """按序号增量取事件（工作台 / 渲染层共用同一条流）。"""
    path = events_path(root, task_id)
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if int(item.get("seq", 0)) > after_seq:
            out.append(item)
        if len(out) >= limit:
            break
    return out


# ---------------- 一级视图：一轮一行 ----------------

def build_round_record(*, task_id: str, round_no: int, ok: bool,
                       reason: str, segments: str, writes: list[str],
                       thinking: str, verify: str, assert_line: str,
                       tokens: int, elapsed_ms: int,
                       hash_of: str = "") -> dict[str, Any]:
    """从已有结构化事实拼一行（**不调模型**，v1.8 §3）。"""
    writes = [item for item in writes if item][-5:]
    return {
        "task_id": task_id,
        "round": int(round_no),
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "epoch": round(time.time(), 3),
        "ok": bool(ok),
        "reason": str(reason or ""),
        "segments": str(segments or ""),
        "writes": writes,
        "thinking": " ".join(str(thinking or "").split())[:ROUND_BODY_CHARS],
        "verify": " ".join(str(verify or "").split())[:ROUND_BODY_CHARS],
        "assert": " ".join(str(assert_line or "").split())[:160],
        "tokens": int(tokens or 0),
        "elapsed_ms": int(elapsed_ms or 0),
        "hash": str(hash_of or ""),
    }


def summary_line(record: dict[str, Any]) -> str:
    """一级视图的可读形式：几十字，够判断"要不要展开这一轮"。"""
    flag = "done" if record.get("ok") else (record.get("reason") or "blocked")
    parts = [
        f"[轮 {record.get('round', 0)}] {record.get('task_id', '')}",
        flag,
        str(record.get("segments", ""))[:80],
    ]
    writes = record.get("writes") or []
    if writes:
        parts.append("写 " + "、".join(writes[:3]))
    if record.get("assert"):
        parts.append("红: " + str(record["assert"])[:60])
    parts.append(f"{record.get('tokens', 0)} token")
    if record.get("hash"):
        parts.append(f"hash={record['hash']}")
    return " | ".join(parts)[:ROUND_LINE_CHARS]


def append_round(root: Path, record: dict[str, Any]) -> bool:
    """追加一轮；同一 (task, round) 已存在就不重复写（可重放）。"""
    if read_round(root, str(record.get("task_id", "")),
                  int(record.get("round", 0))):
        return False
    payload = dict(record)
    payload["line"] = summary_line(record)
    _append(Path(root) / ROUNDS_PATH, json.dumps(payload, ensure_ascii=False))
    return True


def rounds(root: Path) -> list[dict[str, Any]]:
    try:
        lines = (Path(root) / ROUNDS_PATH).read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out


def read_round(root: Path, task_id: str, round_no: int) -> dict[str, Any] | None:
    for item in rounds(root):
        if str(item.get("task_id")) == str(task_id) and int(
                item.get("round", -1)) == int(round_no):
            return item
    return None


def render_round(root: Path, task_id: str, round_no: int) -> str:
    """按需回读一轮：返回可直接追加到末尾 user 的文本。

    只取这一轮，不取整段 history；回读本身是一次 READ，由工具层计数。
    """
    record = read_round(root, task_id, round_no)
    if record is None:
        return ""
    lines = [f"=== 轮次回读 · {task_id} 第 {round_no} 轮 ===",
             f"结果      {'done' if record.get('ok') else (record.get('reason') or 'blocked')}",
             f"段序列    {record.get('segments', '')}"]
    if record.get("writes"):
        lines.append("写入      " + "、".join(record["writes"]))
    for key, label in (("assert", "断言"), ("verify", "验收"),
                       ("thinking", "thinking")):
        value = str(record.get(key, "")).strip()
        if value:
            lines.append(f"{label:<9} {value}")
    lines.append(f"消耗      {record.get('tokens', 0)} token / "
                 f"{record.get('elapsed_ms', 0)} ms")
    events = [item for item in read_events(root, task_id, limit=500)
              if int(item.get("round", 0)) == int(round_no)
              and item.get("tool") and item.get("kind") != "project_select"]
    if events:
        lines.append("工具调用")
        for item in events[-12:]:
            lines.append("  " + _event_line(item))
    return "\n".join(lines)


def _event_line(item: dict[str, Any]) -> str:
    delta = f"+{int(item.get('delta_add', 0))}-{int(item.get('delta_del', 0))}"
    return (f"#{item.get('seq', '?')} {item.get('tool', '')}"
            f" {item.get('file') or ''} {delta}"
            f"{' dup' if item.get('dup') else ''}"
            f"{' hole=' + str(item['hole']) if item.get('hole') else ''}")


# ---------------- 二级视图：全局总结 ----------------

def project_view_path(root: Path) -> Path:
    return Path(root) / PROJECT_PATH


def _split_sections(text: str) -> list[str]:
    """按 `## ` 标题切段；没有标题时返回空（说明是旧文件或空文件）。"""
    sections: list[str] = []
    current: list[str] = []
    for line in (text or "").splitlines():
        if line.startswith("## "):
            if current:
                sections.append("\n".join(current).strip())
            current = [line]
        elif current:
            current.append(line)
    if current:
        sections.append("\n".join(current).strip())
    return sections


def update_project_view(root: Path, record: dict[str, Any]) -> bool:
    """只在"有新的一轮"时追加一段；重复内容不写（版本化 + 硬上限）。"""
    path = project_view_path(root)
    try:
        existing = path.read_text(encoding="utf-8")
    except OSError:
        existing = ""
    sections = _split_sections(existing)
    key = f"## {record.get('ts', '')} · {record.get('task_id', '')} 第 {record.get('round', 0)} 轮"
    if any(section.startswith(key) for section in sections):
        return False
    totals = rounds(root)
    done = sum(1 for item in totals if item.get("ok"))
    body = [
        key,
        f"- 结果: {'done' if record.get('ok') else (record.get('reason') or 'blocked')}",
        f"- 动作: {record.get('segments', '')}",
    ]
    if record.get("writes"):
        body.append("- 写入: " + "、".join(record["writes"]))
    if record.get("assert"):
        body.append("- 红点: " + str(record["assert"]))
    body.append(f"- 累计: {len(totals)} 轮 / {done} 轮通过")
    sections = (sections + ["\n".join(body)])[-PROJECT_MAX_SECTIONS:]
    text = (VIEW_HEADER
            + "\n# 项目记忆（自动生成，删掉可重放重建）\n\n"
            + "\n\n".join(sections) + "\n")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError:
        return False
    return True


def rebuild_views(root: Path) -> str:
    """把视图删掉、从事件与轮次视图重放重建（原文一点不脏）。"""
    path = project_view_path(root)
    path.unlink(missing_ok=True)
    for record in rounds(root):
        update_project_view(root, record)
    return str(path) if path.is_file() else ""


# ---------------- 按需回读：长文件切块 ----------------

def chunk_id_for(rel: str, index: int, sha: str = "") -> str:
    stem = _safe(Path(str(rel)).name)[:40]
    tail = (sha or "")[:6]
    return f"chk-{stem}-{index}" + (f"-{tail}" if tail else "")


def chunk_file(root: Path, rel: str, text: str,
               max_lines: int = CHUNK_LINES) -> list[dict[str, Any]]:
    """按行切块落盘并登记索引；返回块清单（不返回正文，省上下文）。

    只对"确实很长的文件"切：短文件切块反而多一次往返（v1.8 §4）。
    """
    lines = text.splitlines()
    chunks: list[dict[str, Any]] = []
    total = max(1, (len(lines) + max_lines - 1) // max_lines)
    index = _read_json(Path(root) / INDEX_PATH)
    bucket = index.setdefault("chunks", {})
    for number in range(total):
        start = number * max_lines + 1
        end = min(len(lines), (number + 1) * max_lines)
        body = "\n".join(lines[start - 1:end])
        cid = chunk_id_for(rel, number + 1)
        target = Path(root) / CHUNKS_DIR / f"{cid}.txt"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        except OSError:
            continue
        bucket[cid] = {"file": str(rel), "start": start, "end": end,
                       "chars": len(body), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        chunks.append({"chunk_id": cid, "start": start, "end": end,
                       "chars": len(body)})
    _write_json(Path(root) / INDEX_PATH, index)
    return chunks


def read_chunk(root: Path, chunk_id: str) -> tuple[str, dict[str, Any]]:
    """按 chunk_id 取回一块；返回 (正文, 索引元数据)。"""
    index = _read_json(Path(root) / INDEX_PATH)
    meta = (index.get("chunks") or {}).get(str(chunk_id)) or {}
    if not meta:
        return "", {}
    path = Path(root) / CHUNKS_DIR / f"{_safe(chunk_id)}.txt"
    try:
        return path.read_text(encoding="utf-8"), dict(meta, chunk_id=chunk_id)
    except OSError:
        return "", {}


# ---------------- 文件指纹索引 ----------------

def index_file(root: Path, rel: str, sha: str, chars: int = 0) -> None:
    index = _read_json(Path(root) / INDEX_PATH)
    files = index.setdefault("files", {})
    files[str(rel)] = {"sha": sha, "chars": int(chars),
                       "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _write_json(Path(root) / INDEX_PATH, index)


def file_fingerprint(root: Path, rel: str) -> str:
    index = _read_json(Path(root) / INDEX_PATH)
    return str(((index.get("files") or {}).get(str(rel)) or {}).get("sha", ""))


def describe(root: Path) -> dict[str, Any]:
    """自检用：三层记忆各有多少东西。"""
    index = _read_json(Path(root) / INDEX_PATH)
    return {
        "tasks": len((index.get("tasks") or {})),
        "rounds": len(rounds(root)),
        "chunks": len((index.get("chunks") or {})),
        "files": len((index.get("files") or {})),
        "views": str(Path(root) / VIEWS_DIR),
    }
