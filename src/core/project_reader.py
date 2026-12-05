"""项目读取：一次看清目录结构、关键文件开头与 Python 符号。

为什么需要它：
    模型了解一个项目时，常见做法是 list_files 一次、再 read_file 十来次。
    每一步都要把完整历史重发一遍，token 和延迟都按步数涨。
    这里把"看全貌"压成一次调用：目录 + 文件大小 + 关键文件开头 + 符号表。

边界：
    * 只读，不执行、不写盘；
    * 跳过缓存/虚拟环境/隐藏目录与敏感文件；
    * 文件数、关键文件正文、最终输出都有上限，避免反向撑爆上下文。

这个模块不依赖工具层，CLI 与 Agent 工具共用同一份实现。
"""
from __future__ import annotations

import ast
import os
from dataclasses import dataclass
from pathlib import Path

from . import sandbox

# 这些目录永远不看：要么是缓存，要么是依赖，要么是另一个工作区
SKIP_DIRS = {
    ".git", ".agent_cache", ".agent_logs", ".worktrees", ".harness",
    "__pycache__", "node_modules", ".venv", "venv", ".ruff_cache",
    ".pytest_cache", ".mypy_cache", ".idea", ".vscode", "dist", "build",
}

# 只在关键文件里挑这些展示开头
KEY_FILES = (
    "README.md", "readme.md", "README.rst",
    "pyproject.toml", "package.json", "Cargo.toml", "go.mod",
    "requirements.txt", "setup.py", "Makefile", "docker-compose.yml",
)

TEXT_SUFFIXES = {  # 预留：以后要按语言做统计时用
    ".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".kt",
    ".c", ".h", ".cc", ".cpp", ".cs", ".rb", ".php", ".swift",
    ".md", ".txt", ".rst", ".toml", ".json", ".yaml", ".yml", ".ini",
    ".cfg", ".html", ".css", ".scss", ".sql", ".sh", ".ps1",
}

MAX_FILES = 400
MAX_DIRS = 60
MAX_LISTED_FILES = 160
MAX_KEY_FILES = 4
MAX_KEY_CHARS = 1800
MAX_HEAD_CHARS = 600
MAX_SYMBOL_FILES = 12
MAX_SYMBOLS_PER_FILE = 10
DEFAULT_MAX_CHARS = 5000


@dataclass
class ProjectSummary:
    """一次项目概览的结果。"""
    text: str
    files: int
    dirs: int
    truncated: bool


def _collect(root: Path) -> tuple[list[tuple[Path, str]], bool]:
    """收集文件；按数量上限截断并显式标记。"""
    files: list[tuple[Path, str]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in SKIP_DIRS and not d.startswith(".")
        )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if not path.is_file():
                continue
            try:
                rel = path.relative_to(root).as_posix()
            except ValueError:
                continue
            if sandbox.is_sensitive(rel) or name.startswith("."):
                continue
            files.append((path, rel))
            if len(files) >= MAX_FILES:
                return files, True
    return files, False


def _human_size(size: int) -> str:
    if size < 1024:
        return f"{size}B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f}KB"
    return f"{size / 1024 / 1024:.1f}MB"


def _read_head(path: Path, limit: int = MAX_HEAD_CHARS) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    if len(text) > limit:
        return text[:limit] + "\n…（已截断）"
    return text


def _outline_python(path: Path, rel: str) -> str:
    """只列顶层 def/class 与行号；不导入、不执行被检查的代码。"""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return ""
    items: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = sum(1 for child in node.body
                          if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)))
            suffix = f", {methods} methods" if methods else ""
            items.append(f"class {node.name}(L{node.lineno}{suffix})")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            items.append(f"def {node.name}(L{node.lineno})")
        if len(items) >= MAX_SYMBOLS_PER_FILE:
            break
    if not items:
        return ""
    return f"{rel}: " + ", ".join(items)


def summarize_project(root: Path | str, max_chars: int = DEFAULT_MAX_CHARS) -> ProjectSummary:
    """生成项目概览。路径不存在或不是目录时抛 ValueError。"""
    root = Path(root)
    if not root.exists():
        raise ValueError(f"路径不存在: {root}")
    if not root.is_dir():
        raise ValueError(f"不是目录: {root}")

    files, truncated = _collect(root)
    all_dirs: list[str] = []
    for _path, rel in files:
        parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
        if parent and parent not in all_dirs:
            all_dirs.append(parent)

    lines: list[str] = [
        f"项目概览: {root.resolve()}",
        f"文件 {len(files)} | 目录 {len(all_dirs)}"
        + (" | 已达上限，列表被截断" if truncated else ""),
        "",
    ]

    if all_dirs:
        lines.append("[目录] " + "  ".join(sorted(all_dirs)[:MAX_DIRS]))
        lines.append("")

    # Python 符号表：让模型知道"东西在哪"，而不是挨个打开确认。
    # 放在文件列表之前 —— 预算不够时先牺牲列表，不能牺牲符号。
    symbols: list[str] = []
    for path, rel in files:
        if path.suffix != ".py" or len(symbols) >= MAX_SYMBOL_FILES:
            continue
        outline = _outline_python(path, rel)
        if outline:
            symbols.append(outline)
    if symbols:
        lines.append("[符号]")
        lines.extend(symbols)
        lines.append("")

    # 关键文件：只挑几个最可能说明"项目是什么、怎么跑"的
    by_name = {rel.rsplit("/", 1)[-1]: (path, rel) for path, rel in files}
    key_lines: list[str] = []
    key_budget = MAX_KEY_CHARS
    for name in KEY_FILES:
        hit = by_name.get(name)
        if not hit or key_budget <= 0:
            continue
        path, rel = hit
        body = _read_head(path, min(MAX_HEAD_CHARS, key_budget))
        if not body:
            continue
        key_lines.append(f"## {rel}\n{body}")
        key_budget -= len(body)
        if len(key_lines) >= MAX_KEY_FILES:
            break
    if key_lines:
        lines.append("[关键文件]")
        lines.extend(key_lines)
        lines.append("")

    # 文件列表最后放：预算不够时截断它，而不是截断上面的符号与关键文件。
    lines.append("[文件]")
    for path, rel in files[:MAX_LISTED_FILES]:
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        lines.append(f"  {rel}  ({_human_size(size)})")
    if len(files) > MAX_LISTED_FILES:
        lines.append(f"  …其余 {len(files) - MAX_LISTED_FILES} 个文件未列出")

    text = "\n".join(lines).strip()
    if len(text) > max_chars:
        # 在行边界截断，别把半行路径留在输出里
        cut = text[:max_chars]
        if "\n" in cut:
            cut = cut.rsplit("\n", 1)[0]
        text = cut + "\n…（项目概览已截断；可指定 path 缩小范围）"
    return ProjectSummary(text=text, files=len(files),
                          dirs=len(all_dirs), truncated=truncated)
