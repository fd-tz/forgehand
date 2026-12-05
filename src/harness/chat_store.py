"""通用对话会话存储：本地 .harness/chats/<id>.json，不依赖任务。"""
from __future__ import annotations

import json
import time
from pathlib import Path

MAX_CHATS = 80
MAX_MESSAGES = 200


def _root(root: Path) -> Path:
    return Path(root) / ".harness" / "chats"


def _safe(chat_id: str) -> str:
    return "".join(c for c in str(chat_id or "") if c.isalnum() or c in "-_")[:64]


def create(root: Path, title: str = "新对话") -> dict:
    cid = "C" + time.strftime("%Y%m%d%H%M%S") + str(int(time.time() * 1000) % 1000)
    data = {"id": cid, "title": str(title or "新对话")[:80],
            "messages": [], "updated": time.time()}
    save(root, data)
    _prune(root)
    return data


def save(root: Path, data: dict) -> dict:
    cid = _safe(data.get("id", ""))
    if not cid:
        raise ValueError("会话 ID 无效")
    data = dict(data)
    data["id"] = cid
    data["messages"] = list(data.get("messages") or [])[-MAX_MESSAGES:]
    data["updated"] = time.time()
    path = _root(root) / f"{cid}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def load(root: Path, chat_id: str) -> dict | None:
    cid = _safe(chat_id)
    if not cid:
        return None
    try:
        return json.loads((_root(root) / f"{cid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def append(root: Path, chat_id: str, role: str, content: str) -> dict | None:
    data = load(root, chat_id)
    if data is None:
        return None
    data["messages"].append({"role": role, "content": str(content or ""),
                             "ts": time.time()})
    if role == "user" and data.get("title") in ("", "新对话"):
        data["title"] = str(content or "新对话")[:40]
    return save(root, data)


def listing(root: Path) -> list[dict]:
    result = []
    base = _root(root)
    if not base.is_dir():
        return []
    for path in base.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        result.append({"id": data.get("id", path.stem),
                       "title": data.get("title", "新对话"),
                       "updated": data.get("updated", 0),
                       "count": len(data.get("messages") or [])})
    return sorted(result, key=lambda x: x["updated"], reverse=True)[:MAX_CHATS]


def delete(root: Path, chat_id: str) -> bool:
    try:
        (_root(root) / f"{_safe(chat_id)}.json").unlink()
        return True
    except OSError:
        return False


def _prune(root: Path) -> None:
    base = _root(root)
    files = sorted(base.glob("*.json"), key=lambda p: p.stat().st_mtime
                   if p.exists() else 0, reverse=True)
    for path in files[MAX_CHATS:]:
        try:
            path.unlink()
        except OSError:
            pass
