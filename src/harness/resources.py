"""只读资源库：目录 + index.json，显式接入，不执行任何代码。

为什么先做这一层（v2.0 的第一层）：
- 纯文本/图片，零依赖、零执行风险，能立刻用上（图标、导出模板、snippet）；
- 不随主包附带，也不启动时扫盘——只在用户点「接入目录」时读一次 manifest；
- 登记写 `.harness/resources.json`，卸载只删登记，不动用户文件。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

BLOCKED = {".py", ".pyw", ".exe", ".dll", ".bat", ".cmd", ".ps1", ".com",
           ".scr", ".msi", ".jar", ".sh", ".vbs", ".js"}
REGISTRY = "resources.json"
MAX_ITEMS = 500
LANGUAGES = {"python", "cpp", "html", "js"}


def _registry_path(root: Path) -> Path:
    return Path(root) / ".harness" / REGISTRY


def load_registry(root: Path) -> list[dict]:
    path = _registry_path(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    packs = data.get("packs") if isinstance(data, dict) else data
    return [item for item in (packs or []) if isinstance(item, dict)]


def _save(root: Path, packs: list[dict]) -> None:
    path = _registry_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"packs": packs}, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def validate_pack(directory: Path) -> dict:
    """读一次 index.json 并做形状校验；任何可疑路径/可执行文件都拒绝。"""
    directory = Path(directory)
    manifest = directory / "index.json"
    if not manifest.is_file():
        raise ValueError("目录里没有 index.json")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"index.json 解析失败: {exc}") from exc
    pack_id = str(data.get("id") or "").strip()
    if not pack_id or "/" in pack_id or "\\" in pack_id:
        raise ValueError("index.json 缺少合法 id")
    items = data.get("items") or []
    if not isinstance(items, list) or not items:
        raise ValueError("index.json 的 items 为空")
    if len(items) > MAX_ITEMS:
        raise ValueError(f"items 太多（>{MAX_ITEMS}）")
    kind = str(data.get("type") or "assets")
    if kind == "snippets":
        language = str(data.get("language") or "").lower()
        if language not in LANGUAGES:
            raise ValueError(f"补全插件语言只支持 {sorted(LANGUAGES)}")
        snippets = []
        for item in items:
            trigger = str((item or {}).get("trigger") or "").strip()
            insert = str((item or {}).get("insert") or "")
            if not trigger or not insert:
                raise ValueError("补全条目需要 trigger 与 insert")
            snippets.append({"trigger": trigger, "insert": insert,
                             "detail": str(item.get("detail") or "")})
        return {"id": pack_id, "name": str(data.get("name") or pack_id),
                "type": "snippets", "language": language,
                "license": str(data.get("license") or ""),
                "origin": str(data.get("origin") or ""),
                "owner": str(data.get("owner") or ""),
                "path": str(directory.resolve()),
                "items": snippets,
                "imported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    checked = []
    for item in items:
        rel = str((item or {}).get("path") or "").replace("\\", "/").strip()
        if not rel or rel.startswith("/") or ".." in rel.split("/"):
            raise ValueError(f"非法条目路径: {rel!r}")
        target = directory / rel
        if not target.is_file():
            raise ValueError(f"条目不存在: {rel}")
        if target.suffix.lower() in BLOCKED:
            raise ValueError(f"资源库不接收可执行/脚本文件: {rel}")
        checked.append({"path": rel, "name": str(item.get("name") or rel)})
    return {"id": pack_id, "name": str(data.get("name") or pack_id),
            "license": str(data.get("license") or ""),
            "origin": str(data.get("origin") or ""),
            "owner": str(data.get("owner") or ""),
            "path": str(directory.resolve()),
            "items": checked,
            "imported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def add(root: Path, directory: str | Path) -> dict:
    pack = validate_pack(Path(directory).expanduser())
    packs = [p for p in load_registry(root) if p.get("id") != pack["id"]]
    packs.append(pack)
    _save(root, packs)
    try:
        from . import plugin_events

        plugin_events.record(root, "PLG-02", f"接入 {pack.get('id')}",
                             pack=pack.get("id"))
    except Exception:
        pass
    return pack


def listing(root: Path) -> list[dict]:
    result = []
    for pack in load_registry(root):
        directory = Path(pack.get("path") or "")
        exists = directory.is_dir()
        items = pack.get("items") or []
        if pack.get("type") == "snippets":
            # 补全插件没有文件条目，不能按文件缺失算
            result.append({**pack, "exists": exists, "missing": 0,
                           "count": len(items)})
            continue
        missing = sum(1 for item in items
                      if not (directory / str(item.get("path"))).is_file())
        result.append({**pack, "exists": exists, "missing": missing,
                       "count": len(items)})
    return result


def remove(root: Path, pack_id: str) -> bool:
    packs = [p for p in load_registry(root) if p.get("id") != pack_id]
    if len(packs) == len(load_registry(root)):
        return False
    _save(root, packs)
    try:
        from . import plugin_events

        plugin_events.record(root, "PLG-02", f"移除 {pack_id}", pack=pack_id)
    except Exception:
        pass
    return True


def handle(root: Path, data: dict | None = None, action: str = "list") -> dict:
    data = data or {}
    if action == "import":
        return {"ok": True, "pack": add(root, data.get("path", ""))}
    if action == "remove":
        return {"ok": remove(root, str(data.get("id", "")))}
    return {"ok": True, "packs": listing(root)}


def snippets(root: Path, language: str) -> list[dict]:
    """把已接入的补全插件按语言摊平；同 trigger 去重，先接入的优先。"""
    language = str(language or "").lower()
    seen = set()
    result = []
    for pack in load_registry(root):
        if pack.get("type") != "snippets" or pack.get("language") != language:
            continue
        if not Path(pack.get("path") or "").is_dir():
            continue
        for item in pack.get("items") or []:
            trigger = str(item.get("trigger") or "")
            if not trigger or trigger in seen:
                continue
            seen.add(trigger)
            result.append({"trigger": trigger,
                           "insert": str(item.get("insert") or ""),
                           "detail": str(item.get("detail") or "")})
    return result
