"""一键导出日志：把运行日志、事件流、任务状态、脱敏配置打成 zip。

只收集本机诊断材料；不含 API Key / 凭据。给用户一个文件即可发回排障。
"""
from __future__ import annotations

import json
import platform
import sys
import time
import zipfile
from pathlib import Path

SENSITIVE = ("key", "token", "password", "secret", "credential", "authorization")
MAX_LOG_BYTES = 40 * 1024 * 1024


def _sanitize(value):
    if isinstance(value, dict):
        return {str(k): _sanitize(v) for k, v in value.items()
                if not any(word in str(k).lower() for word in SENSITIVE)}
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


def _add(zf: zipfile.ZipFile, path: Path, arcname: str, state: dict) -> None:
    try:
        if not path.is_file():
            return
        size = path.stat().st_size
        if state["bytes"] + size > MAX_LOG_BYTES:
            return
        zf.write(path, arcname)
        state["bytes"] += size
        state["files"] += 1
    except OSError:
        return


def export(root: Path, config: dict, dest_dir: str | Path | None = None) -> dict:
    root = Path(root).resolve()
    if dest_dir:
        dest = Path(dest_dir).resolve()
    else:
        from ..core.export import detect_desktop

        dest = detect_desktop() or root
    dest.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    target = dest / f"锻匠日志_{stamp}.zip"
    state = {"files": 0, "bytes": 0}
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in ("app.log", "diagnose.txt", "使用说明.txt"):
            _add(zf, root / rel, rel, state)
        for base_name, prefix in ((".agent_logs", "logs"), (".harness/events", "events")):
            base = root / base_name
            if base.is_dir():
                for path in sorted(base.rglob("*")):
                    if path.is_file() and path.suffix in (".jsonl", ".log", ".txt"):
                        _add(zf, path, f"{prefix}/{path.relative_to(base)}", state)
        for rel in (".harness/tasks.json", ".harness/index.json",
                    ".harness/lessons.md", ".harness/progress.md",
                    ".harness/control.json"):
            _add(zf, root / rel, rel, state)
        zf.writestr("config.sanitized.json", json.dumps(
            _sanitize(config), ensure_ascii=False, indent=2))
        zf.writestr("system.txt", "\n".join([
            f"product=forgehand",
            f"python={sys.version.split()[0]}",
            f"platform={platform.platform()}",
            f"root={root}",
        ]) + "\n")
    return {"path": str(target), "files": state["files"],
            "bytes": target.stat().st_size}
