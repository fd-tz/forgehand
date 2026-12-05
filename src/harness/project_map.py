"""接手已有项目：本地扫描结构，给大项目一个可读的入口地图。"""
from __future__ import annotations

import os
import time
from collections import Counter
from pathlib import Path

SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
             ".pytest_cache", ".ruff_cache", ".mypy_cache", ".harness", ".agent_logs",
             "dist", "build", "target", ".next", ".idea", ".vscode"}
ENTRY_NAMES = ("README.md", "README.txt", "pyproject.toml", "package.json",
               "requirements.txt", "Cargo.toml", "go.mod", "pom.xml",
               "index.html", "main.py", "app.py", "src/main.py", "src/index.js",
               "src/App.tsx", "manage.py", "Dockerfile")
LANG = {".py": "Python", ".js": "JS", ".ts": "TS", ".tsx": "TSX", ".jsx": "JSX",
        ".html": "HTML", ".css": "CSS", ".go": "Go", ".rs": "Rust", ".java": "Java",
        ".c": "C", ".cpp": "C++", ".cs": "C#", ".md": "Markdown", ".json": "JSON"}


def scan(root: Path, max_files: int = 4000) -> dict:
    root = Path(root)
    files: list[Path] = []
    dirs: list[str] = []
    for base, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        rel = Path(base).relative_to(root)
        if len(rel.parts) <= 2:
            dirs.extend(str(rel / d).replace("\\", "/") for d in dirnames)
        for name in filenames:
            if len(files) >= max_files:
                break
            files.append(Path(base) / name)
        if len(files) >= max_files:
            break
    ext = Counter(p.suffix.lower() for p in files)
    langs = [(LANG.get(suffix, suffix or "other"), n)
             for suffix, n in ext.most_common(12) if suffix]
    tests = [p for p in files if "test" in p.name.lower() or "spec" in p.name.lower()]
    entries = [p for p in files if p.relative_to(root).as_posix() in ENTRY_NAMES]
    total = sum(p.stat().st_size for p in files if p.is_file())
    return {"root": str(root), "files": len(files), "dirs": sorted(set(dirs))[:60],
            "languages": langs, "entries": [p.relative_to(root).as_posix() for p in entries][:12],
            "tests": len(tests), "bytes": total, "truncated": len(files) >= max_files}


_SCAN_CACHE: dict[str, tuple[float, float, dict]] = {}


def scan_cached(root: Path, max_files: int = 4000) -> dict:
    try:
        key = str(Path(root).resolve())
        stamp = Path(root).stat().st_mtime_ns
        now = time.time()
        hit = _SCAN_CACHE.get(key)
        if hit and hit[0] == stamp and now - hit[1] < 5:
            return hit[2]
        info = scan(root, max_files=max_files)
        _SCAN_CACHE[key] = (stamp, now, info)
        return info
    except Exception:
        return scan(root, max_files=max_files)


def markdown(info: dict) -> str:
    lines = [f"- 根目录：{info['root']}", f"- 文件：{info['files']} 个，约 {info['bytes']//1024} KB",
             f"- 测试文件：{info['tests']} 个"]
    if info["languages"]:
        lines.append("- 语言：" + "、".join(f"{name} {n}" for name, n in info["languages"]))
    if info["entries"]:
        lines.append("- 入口/配置：" + "、".join(info["entries"]))
    if info["dirs"]:
        lines.append("- 顶层目录：" + "、".join(info["dirs"][:20]))
    if info["truncated"]:
        lines.append("- 注意：文件很多，只列出了前 4000 个；不要一次读完，先读入口和测试。")
    return "\n".join(lines)


def prompt_note(root: Path, profile: str) -> str:
    """给代码任务的项目地图；写作/研究不扫。"""
    if profile != "code":
        return ""
    try:
        info = scan_cached(Path(root))
    except OSError:
        return ""
    if not info["files"]:
        return ""
    return ("\n\n## 项目结构（接手已有项目）\n" + markdown(info) +
            "\n修改已有项目时：先读入口/配置和相关测试，再小步改；"
            "不要重写整个项目，不要一次读完所有文件。\n")
