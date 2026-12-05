"""测试发现：别让 Planner 猜 `tests/` 在哪。

判定顺序（全部离线、只读）：
1. `pytest.ini` / `pyproject.toml` / `setup.cfg` / `tox.ini` 里的 testpaths；
2. 常见目录里的 `test_*.py` / `*_test.py`；
3. 任意位置的测试文件（取其父目录）；
4. 有 `package.json` 的 test 脚本（没有 Python 测试时）。

只返回命令字符串，不执行任何东西；执行仍走 verify 的沙箱。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", ".worktrees",
             ".harness", ".agent_cache", "__pycache__", ".pytest_cache"}
CONFIG_FILES = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini")
COMMON_DIRS = ("tests", "src/tests", "test", "spec", "app/tests")


def test_files(root: Path, limit: int = 400) -> list[Path]:
    found: list[Path] = []
    root = Path(root)
    for pattern in ("test_*.py", "*_test.py"):
        for path in root.rglob(pattern):
            try:
                rel_parts = path.relative_to(root).parts
            except ValueError:
                rel_parts = path.parts
            if any(part in SKIP_DIRS for part in rel_parts):
                continue
            found.append(path)
            if len(found) >= limit:
                return found
    return found


def _config_paths(root: Path) -> list[str]:
    """从 pytest 配置里读 testpaths；解析失败就当没写。"""
    for name in CONFIG_FILES:
        path = root / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = re.search(r"testpaths\s*=\s*\[?\s*([^\n\]]+)", text)
        if not match:
            continue
        raw = match.group(1)
        items = [item.strip().strip("'\"") for item in re.split(r"[,\s]+", raw)]
        dirs = [item for item in items if item and (root / item).is_dir()]
        if dirs:
            return dirs
    return []


def discover_test_command(root: Path) -> str | None:
    root = Path(root)
    if not root.is_dir():
        return None
    configured = _config_paths(root)
    if configured:
        return "python -m pytest " + " ".join(configured) + " -q"
    files = test_files(root)
    if files:
        dirs: list[str] = []
        for rel in COMMON_DIRS:
            if (root / rel).is_dir() and any(
                    rel in path.parent.as_posix() for path in files):
                dirs.append(rel)
        if not dirs:
            parents = {path.parent for path in files}
            if parents == {root}:
                return "python -m pytest -q"
            dirs = sorted({path.parent.relative_to(root).as_posix()
                           for path in files})[:3]
        return "python -m pytest " + " ".join(dirs) + " -q"
    package = root / "package.json"
    if package.is_file():
        try:
            data = json.loads(package.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if (data.get("scripts") or {}).get("test"):
            return "npm test"
    return None


def command_looks_wrong(command: str, root: Path) -> bool:
    """命令里写了不存在的测试路径 → 视为"该换一条"。"""
    for token in str(command).split():
        clean = token.strip("'\"")
        if "/" in clean or clean.endswith(".py"):
            if any(mark in clean for mark in ("test", "tests", "spec")):
                if not (Path(root) / clean).exists():
                    return True
    return False
