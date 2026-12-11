"""插件包 Phase 1：安全导入、权限清单、安装/卸载；不执行插件代码。"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from pathlib import Path

from .plugin_package import inspect_manifest, safe_extract_zip
from . import plugin_signature

TEMP_NAME = ".harness/plugin_tmp"
WARNINGS = {
    "network": "申请联网权限，可能向外发送数据，请确认来源可靠",
    "file_write": "申请写入白名单目录，安装前请核对路径",
    "execute_command": "申请执行终端命令，第一版不会自动执行",
}


def _plugins(root: Path) -> Path:
    return Path(root) / "plugins"



def _safe_target(root: Path, plugin_id: str) -> Path:
    """把插件 id 解析到 plugins/ 内；拒绝绝对路径、..、分隔符和空 id。"""
    raw = str(plugin_id or "").strip()
    if not raw or raw.startswith(".") or ".." in raw or "/" in raw or "\\" in raw:
        raise ValueError("插件 ID 非法（不允许 .. 或隐藏目录）")
    base = _plugins(root).resolve()
    target = (base / raw).resolve()
    if target == base or not target.is_relative_to(base):
        raise ValueError("插件 ID 包含非法路径穿越")
    return target


def _current_official(folder: Path) -> bool:
    """按当前包内 signature.sig 现场验签，不信任 .installed.json 缓存。"""
    try:
        return plugin_signature.verify(folder)
    except (ValueError, OSError):
        return False


def _temp(root: Path, token: str) -> Path:
    return Path(root) / TEMP_NAME / token


def inspect(root: Path, zip_path: str) -> dict:
    src = Path(str(zip_path or ""))
    if not src.is_file() or src.suffix.lower() != ".zip":
        raise ValueError("请选择 .zip 插件包")
    token = uuid.uuid4().hex
    temp = _temp(root, token)
    files = safe_extract_zip(src, temp)
    manifest = inspect_manifest(temp)
    official = plugin_signature.verify(temp)
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    warnings = []
    for key in (manifest.get("permissions") or {}):
        if key in WARNINGS:
            warnings.append(WARNINGS[key])
    return {"token": token, "manifest": manifest, "files": len(files),
            "official": official, "sha256": digest, "warnings": warnings,
            "size": sum((temp / f).stat().st_size for f in files)}


def install(root: Path, token: str) -> dict:
    temp = _temp(root, str(token or ""))
    if not temp.is_dir():
        raise ValueError("导入会话已过期，请重新选择 ZIP")
    manifest = inspect_manifest(temp)
    official = plugin_signature.verify(temp)
    target = _safe_target(root, str(manifest["id"]))
    if target.exists():
        raise ValueError(f"插件已安装：{manifest['id']}")
    _plugins(root).mkdir(parents=True, exist_ok=True)
    shutil.move(str(temp), str(target))
    meta = {"manifest": manifest, "official": official,
            "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "sha256": _hash_dir(target)}
    (target / ".installed.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def listing(root: Path) -> list[dict]:
    base = _plugins(root)
    rows = []
    if not base.is_dir():
        return rows
    for folder in sorted(base.iterdir()):
        if not folder.is_dir():
            continue
        try:
            meta = json.loads((folder / ".installed.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        # 徽章只看当前文件夹里的 signature.sig；重装/改名/换 id 不迁移旧缓存。
        meta = dict(meta)
        meta["official"] = _current_official(folder)
        rows.append(meta)
    return rows


def remove(root: Path, plugin_id: str) -> bool:
    target = _safe_target(root, plugin_id)
    if not target.exists():
        return False
    shutil.rmtree(target)
    return True


def icon(root: Path, plugin_id: str) -> tuple[bytes, str] | None:
    try:
        target = _safe_target(root, plugin_id) / "icon.png"
    except ValueError:
        return None
    if not target.is_file() or target.stat().st_size > 512 * 1024:
        return None
    return target.read_bytes(), "image/png"


def _hash_dir(path: Path) -> str:
    h = hashlib.sha256()
    for item in sorted(path.rglob("*")):
        if item.is_file() and item.name != ".installed.json":
            h.update(item.relative_to(path).as_posix().encode())
            h.update(item.read_bytes())
    return h.hexdigest()


def discard(root: Path, token: str) -> None:
    shutil.rmtree(_temp(root, str(token or "")), ignore_errors=True)
