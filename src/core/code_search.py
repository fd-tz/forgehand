# src/core/code_search.py
from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Iterator

DEFAULT_SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".harness",
    ".agent_logs",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

MAX_FILE_BYTES = 1024 * 1024
MAX_TEXT_CHARS = 240


def _is_probably_binary(sample: bytes) -> bool:
    if not sample:
        return False
    return b"\x00" in sample


def _read_text_file(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        with path.open("rb") as f:
            sample = f.read(8192)
        if _is_probably_binary(sample):
            return None
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return None


def _iter_files(root: Path, subpath: str, glob: str) -> Iterator[Path]:
    base = root
    if subpath:
        base = root / subpath

    if not base.exists() or not base.is_dir():
        return

    for path in base.rglob("*"):
        try:
            if not path.is_file():
                continue

            # directory skip check
            rel_parts = path.relative_to(root).parts
            if any(part in DEFAULT_SKIP_DIRS for part in rel_parts[:-1]):
                continue

            if glob and not fnmatch.fnmatch(path.name, glob):
                continue

            yield path
        except Exception:
            continue


def search(
    root: Path,
    query: str,
    path: str = "",
    glob: str = "",
    max_results: int = 30,
) -> list[dict]:
    if not query:
        return []

    root = Path(root)
    needle = query.lower()
    results: list[dict] = []

    for file_path in _iter_files(root, path, glob):
        if max_results is not None and len(results) >= max_results:
            break

        text = _read_text_file(file_path)
        if text is None:
            continue

        rel = file_path.relative_to(root).as_posix()

        for idx, line in enumerate(text.splitlines(), start=1):
            if needle in line.lower():
                results.append(
                    {
                        "path": rel,
                        "line": idx,
                        "text": line[:MAX_TEXT_CHARS],
                    }
                )
                if max_results is not None and len(results) >= max_results:
                    break

    results.sort(key=lambda x: (x["path"], x["line"]))
    if max_results is not None:
        results = results[:max_results]
    return results


_SYMBOL_PATTERN = re.compile(
    r"^\s*(?:"
    r"(?:def|class)\s+(?P<py>[A-Za-z_][\w]*)"
    r"|"
    r"function\s+(?P<js>[A-Za-z_$][\w$]*)"
    r"|"
    r"const\s+(?P<ts>[A-Za-z_$][\w$]*)\s*="
    r")",
    re.MULTILINE,
)


def find_symbols(root: Path, name: str, max_results: int = 20) -> list[dict]:
    if not name:
        return []

    root = Path(root)
    results: list[dict] = []
    escaped = re.escape(name)
    pattern = re.compile(
        r"^\s*(?:"
        rf"def\s+{escaped}\b"
        rf"|class\s+{escaped}\b"
        rf"|function\s+{escaped}\s*\("
        rf"|const\s+{escaped}\s*="
        r")",
        re.MULTILINE,
    )

    for file_path in _iter_files(root, "", ""):
        if len(results) >= max_results:
            break

        if file_path.suffix not in {".py", ".js", ".ts", ".tsx", ".jsx"}:
            continue

        text = _read_text_file(file_path)
        if text is None:
            continue

        rel = file_path.relative_to(root).as_posix()

        for idx, line in enumerate(text.splitlines(), start=1):
            if pattern.match(line):
                results.append(
                    {
                        "path": rel,
                        "line": idx,
                        "text": line[:MAX_TEXT_CHARS],
                    }
                )
                if len(results) >= max_results:
                    break

    results.sort(key=lambda x: (x["path"], x["line"]))
    return results[:max_results]
