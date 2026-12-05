"""`.agentignore`：像 .gitignore 一样排除 Agent 不该碰的文件。

P4 的边界：不是所有文件都该让模型看见。用户把密钥、生成物、私人笔记
放进工作区时，需要一条可预期的黑名单，而不是靠 prompt 提醒。

实现刻意保持简单：逐行 glob，支持注释、目录后缀 `/`、`**`；不做完整的
gitignore 语义（那套规则本身很容易实现错）。无法匹配的复杂模式不静默生效。
"""
from __future__ import annotations

from pathlib import Path, PurePosixPath

DEFAULT_PATTERNS = (
    ".env", ".env.*", ".key_store", "*.pem", "*.key",
    ".git/", ".agent_cache/", ".worktrees/", "__pycache__/",
    "node_modules/", ".venv/", "venv/",
)


def load(workspace: Path) -> list[str]:
    """读工作区 .agentignore；没有就用默认黑名单。"""
    path = Path(workspace) / ".agentignore"
    patterns: list[str] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                patterns.append(line)
    except OSError:
        pass
    return patterns or list(DEFAULT_PATTERNS)


def is_ignored(rel_path: str, patterns: list[str] | None = None) -> bool:
    """路径是否命中黑名单。相对路径按 posix 处理。"""
    text = str(rel_path).replace("\\", "/")
    if text.startswith("./"):
        text = text[2:]
    if not text:
        return False
    pure = PurePosixPath(text)
    for raw in patterns or DEFAULT_PATTERNS:
        pattern = raw.strip()
        if not pattern or pattern.startswith("!"):
            continue
        if pattern.endswith("/"):
            prefix = pattern.rstrip("/")
            if text == prefix or text.startswith(prefix + "/"):
                return True
            continue
        if pure.match(pattern) or any(parent.match(pattern) for parent in pure.parents):
            return True
    return False
