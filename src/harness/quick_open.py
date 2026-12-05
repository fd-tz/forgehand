# src/harness/quick_open.py
from __future__ import annotations

import ast
import re
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".harness",
    ".agent_logs",
    ".pytest_cache",
    ".ruff_cache",
}

WORD_RE = re.compile(r"[A-Za-z0-9_]+")
JS_SYMBOL_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)"
    r"|^\s*(?:export\s+)?class\s+([A-Za-z_$][\w$]*)"
    r"|^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)",
    re.MULTILINE,
)


def build_index(root: Path, max_files: int = 20000) -> list[str]:
    try:
        root = Path(root)
        if not root.exists() or not root.is_dir():
            return []
    except Exception:
        return []

    files: list[str] = []
    stack: list[Path] = [root]

    while stack and len(files) < max_files:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except Exception:
            continue

        for entry in entries:
            try:
                name = entry.name
                if entry.is_dir():
                    if name in SKIP_DIRS or name.startswith("."):
                        continue
                    stack.append(entry)
                elif entry.is_file():
                    rel = entry.relative_to(root).as_posix()
                    files.append(rel)
                    if len(files) >= max_files:
                        break
            except Exception:
                continue

    return files


def fuzzy_score(path: str, query: str) -> int:
    try:
        if not query:
            return 0
        path_l = path.lower()
        query_l = query.lower()
        if len(query_l) > len(path_l):
            return -1
        positions = []
        start = 0
        for ch in query_l:
            idx = path_l.find(ch, start)
            if idx < 0:
                return -1
            positions.append(idx)
            start = idx + 1
        span = positions[-1] - positions[0] + 1
        # 越紧凑越高分；连续命中、词首命中额外加分。
        score = 60 - span * 2 - min(len(path_l), 200) // 10
        for prev, cur in zip(positions, positions[1:]):
            if cur == prev + 1:
                score += 8
        for pos in positions:
            if pos == 0 or not path_l[pos - 1].isalnum():
                score += 5
        basename = path_l.rsplit("/", 1)[-1]
        if query_l in basename:
            score += 20
        if basename.startswith(query_l):
            score += 15
        return int(score)
    except Exception:
        return -1


_INDEX_CACHE: dict[str, tuple[float, int, list[str]]] = {}


def _cached_index(root: Path, max_files: int = 20000) -> list[str]:
    try:
        key = str(Path(root).resolve())
        stamp = Path(root).stat().st_mtime_ns
        now = time.time()
        hit = _INDEX_CACHE.get(key)
        if hit and hit[0] == stamp and now - hit[1] < 3:
            return list(hit[2])
        files = build_index(root, max_files=max_files)
        _INDEX_CACHE[key] = (stamp, now, list(files))
        return files
    except Exception:
        return build_index(root, max_files=max_files)


def quick_open(root: Path, query: str, limit: int = 50) -> list[dict]:
    try:
        files = _cached_index(root)
        if not query:
            return [{"path": p, "score": 0} for p in files[: max(0, limit)]]

        scored: list[tuple[int, str]] = []
        for p in files:
            score = fuzzy_score(p, query)
            if score >= 0:
                scored.append((score, p))

        scored.sort(key=lambda x: (-x[0], x[1]))
        return [{"path": p, "score": s} for s, p in scored[: max(0, limit)]]
    except Exception:
        return []


def outline(root: Path, rel_path: str) -> list[dict]:
    try:
        root = Path(root)
        path = (root / rel_path).resolve()

        root_resolved = root.resolve()
        if path != root_resolved and root_resolved not in path.parents:
            return []
        if not path.exists() or not path.is_file():
            return []

        suffix = path.suffix.lower()
        if suffix == ".py":
            return _outline_python(path)
        if suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
            return _outline_js(path)
        return []
    except Exception:
        return []


def _outline_python(path: Path) -> list[dict]:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=str(path))
    except Exception:
        return []

    symbols: list[dict] = []
    stack: list[str] = []

    class Visitor(ast.NodeVisitor):
        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            symbols.append(
                {
                    "name": node.name,
                    "kind": "class",
                    "line": node.lineno,
                    "column": node.col_offset,
                    "level": len(stack),
                }
            )
            stack.append(node.name)
            self.generic_visit(node)
            stack.pop()

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            symbols.append(
                {
                    "name": node.name,
                    "kind": "function",
                    "line": node.lineno,
                    "column": node.col_offset,
                    "level": len(stack),
                }
            )
            stack.append(node.name)
            self.generic_visit(node)
            stack.pop()

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            symbols.append(
                {
                    "name": node.name,
                    "kind": "function",
                    "line": node.lineno,
                    "column": node.col_offset,
                    "level": len(stack),
                }
            )
            stack.append(node.name)
            self.generic_visit(node)
            stack.pop()

    try:
        Visitor().visit(tree)
    except Exception:
        return []

    symbols.sort(key=lambda item: item["line"])
    return symbols


def _outline_js(path: Path) -> list[dict]:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []

    symbols: list[dict] = []
    for match in JS_SYMBOL_RE.finditer(source):
        name = match.group(1) or match.group(2) or match.group(3)
        if not name:
            continue
        start = match.start()
        if source and source[start] == "\n":
            start += 1
        line = source.count("\n", 0, start) + 1
        kind = "function"
        if match.group(2):
            kind = "class"
        elif match.group(3):
            kind = "constant"
        symbols.append(
            {
                "name": name,
                "kind": kind,
                "line": line,
                "column": match.start() - source.rfind("\n", 0, match.start()) - 1,
                "level": 0,
            }
        )

    return symbols
