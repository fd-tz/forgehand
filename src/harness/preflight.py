"""开跑前预检：挡住「项目里没代码却让 AI 改代码」的假任务。

这是 DSH `agent/pre-step` 拒绝非法输入的最小版本：不进入 Planner、
不花 token，直接给用户可操作的错误。
"""
from __future__ import annotations

from pathlib import Path

SKIP_DIRS = {".harness", ".agent_cache", ".agent_logs", ".git", "__pycache__",
             "build", "dist", "node_modules", ".pytest_cache", ".ruff_cache", ".worktrees"}
CODE_SUFFIXES = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs",
                 ".c", ".cc", ".cpp", ".h", ".hpp", ".cs", ".rb", ".php",
                 ".html", ".css", ".lua", ".swift", ".kt"}
MODIFY_WORDS = ("改", "修复", "调整", "优化", "重命名", "删除", "替换",
                "更新", "升级", "补", "加", "换")


def has_code(workspace: Path, limit: int = 1) -> bool:
    """工作区里有没有至少一个源码文件（跳过 .harness/缓存/构建目录）。"""
    workspace = Path(workspace)
    if not workspace.is_dir():
        return False
    count = 0
    for path in workspace.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in CODE_SUFFIXES:
            continue
        rel = path.relative_to(workspace)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        count += 1
        if count >= limit:
            return True
    return False


def check(task, workspace: Path) -> str:
    """返回空串表示可开跑；否则返回给用户看的具体原因。"""
    title = str(getattr(task, "title", "") or "")
    profile = str(getattr(task, "profile", "") or "code")
    if profile != "code":
        return ""
    if (Path(workspace) / "Forgehand.exe").is_file():
        return ("当前项目是锻匠的程序目录（里面有 Forgehand.exe），不是你的代码项目。"
                "请点顶部「项目路径」选择真正的项目根，或先「选择文件夹」；"
                "本次不会进入 Planner，也不会消耗模型 token。")
    if not any(word in title for word in MODIFY_WORDS):
        return ""
    if has_code(workspace):
        return ""
    app_root = (Path(workspace) / "Forgehand.exe").is_file()
    hint = ("这看起来是锻匠的程序目录，不是代码项目。"
            if app_root else "当前项目里没有找到可修改的源码。")
    return (f"{hint}任务「{title[:50]}」是在改已有代码，但项目里没有 .py/.js/"
            "src 等源文件。请先在上方「项目路径」选择真正的项目根"
            "（例如包含 snake.py 或 src/snake 的目录），再运行任务。"
            "本次不会进入 Planner，也不会消耗模型 token。")


def guard(store, project, task_id: str, mode: str) -> None:
    if task_id and mode in ("auto", "run", "pipeline", "split"):
        problem = check(store.get(task_id), project)
        if problem:
            raise ValueError(problem)
