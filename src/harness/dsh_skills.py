"""DSH skill L2：只读技能正文 -> 本地可启用提示词，不执行 Node 代码。"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from . import dsh_compat

MAX_CHARS = 200_000
MAX_PROMPT_CHARS = 12_000


def _dir(root: Path) -> Path:
    return Path(root) / ".harness" / "skills"


def _safe_id(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", str(name or "skill")).strip("-.")[:60]
    digest = hashlib.sha256(str(name).encode("utf-8")).hexdigest()[:8]
    return f"{base or 'skill'}-{digest}"


def install(root: Path, source: str) -> dict:
    """只允许安装 dsh_compat 能发现的 skill，避免任意文件读取。"""
    allowed = {str(Path(item["path"]).resolve()): item
               for item in dsh_compat.discover_skills(Path(root))}
    path = Path(str(source or "")).resolve()
    item = allowed.get(str(path))
    if item is None:
        raise ValueError("只能启用已发现的 DSH skill")
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text) > MAX_CHARS:
        raise ValueError("skill 文件过大")
    meta, body = dsh_compat._frontmatter(text)
    data = {"id": _safe_id(item.get("name", path.stem)),
            "name": str(item.get("name") or path.stem),
            "description": str(item.get("description") or meta.get("description") or ""),
            "body": body.strip()[:MAX_CHARS],
            "source": str(path), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    target = _dir(root) / f"{data['id']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    return data


def listing(root: Path) -> list[dict]:
    rows = []
    for path in sorted(_dir(root).glob("*.json")):
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        rows.append({"id": d.get("id", path.stem), "name": d.get("name", ""),
                     "description": d.get("description", ""),
                     "source": d.get("source", ""), "at": d.get("at", "")})
    return rows


def remove(root: Path, skill_id: str) -> bool:
    target = (_dir(root) / f"{_safe_id(skill_id)}.json")
    # 已安装 id 本身包含 hash，直接按传入 id 查找更稳
    if not target.exists():
        for path in _dir(root).glob("*.json"):
            try:
                if json.loads(path.read_text(encoding="utf-8")).get("id") == skill_id:
                    target = path
                    break
            except (OSError, ValueError):
                continue
    try:
        target.unlink()
        return True
    except OSError:
        return False


def prompt(root: Path, ids: list | None) -> str:
    """把启用的 skill 正文拼成 system 提示；最多 3 个、总长上限。"""
    chunks = []
    for skill_id in list(ids or [])[:3]:
        for path in _dir(root).glob("*.json"):
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if d.get("id") == skill_id:
                chunks.append(f"## 技能：{d.get('name', '')}\n{d.get('body', '')}")
                break
    text = "\n\n".join(chunks)
    return text[:MAX_PROMPT_CHARS]
