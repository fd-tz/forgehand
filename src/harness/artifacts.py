"""任务成果：不让人翻代码，也能看见「做出来的东西」。

一个任务的产物在它自己的工作区（`.worktrees/<任务ID>/`）。这里只做三件事：
列文件（给非程序员看的分类）、只读预览静态文件、把文件内容读给代码面板。
"""
from __future__ import annotations

import re
from pathlib import Path

WEB = {".html": "text/html; charset=utf-8", ".css": "text/css",
       ".js": "application/javascript", ".json": "application/json",
       ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
       ".gif": "image/gif", ".svg": "image/svg+xml", ".webp": "image/webp"}
IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp"}
CODE = {".py", ".js", ".ts", ".html", ".css", ".json", ".md", ".txt", ".toml",
        ".yaml", ".yml", ".sh", ".bat"}
SKIP = {".harness", ".agent_cache", ".agent_logs", "__pycache__", ".git",
        "node_modules", ".pytest_cache", "assets_external"}


def workspace_for(root: Path, config: dict, task, store,
                  project: Path | None = None) -> Path:
    """按 loop.workspace_for 的同一规则算任务工作区（含祖先）。"""
    base = (Path(root) / str(config.get("workspace") or ".worktrees/task-001"))
    base = base.resolve()
    direct = bool(config.get("workspace_direct", False))
    if direct:
        return base
    base = base.parent
    root_id = task.id
    seen = {root_id}
    while True:
        try:
            current = store.get(root_id)
        except Exception:
            break
        parent = getattr(current, "parent", None)
        if not parent or parent in seen:
            break
        seen.add(parent)
        root_id = parent
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", root_id) or "task"
    workspace = (base / safe).resolve()
    # UI 直接打开的项目可能没有 .worktrees（任务写在项目根）：回退到项目根，
    # 否则「打开文件夹/看作品」会 WinError 2。
    if not workspace.is_dir() and project is not None and Path(project).is_dir():
        return Path(project).resolve()
    return workspace


def _files(workspace: Path, limit: int = 200) -> list[dict]:
    items: list[dict] = []
    if not workspace.is_dir():
        return items
    for path in sorted(workspace.rglob("*")):
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(workspace)
        except ValueError:
            continue
        if any(part in SKIP for part in rel.parts):
            continue
        suffix = path.suffix.lower()
        kind = ("image" if suffix in IMAGE else "web" if suffix == ".html"
                else "code" if suffix in CODE else "other")
        items.append({"path": rel.as_posix(), "name": path.name, "kind": kind,
                      "size": path.stat().st_size})
        if len(items) >= limit:
            break
    return items


def _runnable(workspace: Path) -> str:
    """找真正能跑起来的入口：优先包（__main__.py），其次常见入口文件。"""
    if not workspace.is_dir():
        return ""
    for folder in sorted(workspace.iterdir()):
        if folder.is_dir() and (folder / "__main__.py").is_file():
            return f"-m {folder.name}"
    for name in ("main.py", "app.py", "run.py"):
        if (workspace / name).is_file():
            return name
    return ""


def describe(root: Path, config: dict, task, store, project: Path | None = None) -> dict:
    workspace = workspace_for(root, config, task, store, project)
    files = _files(workspace)
    html = [item for item in files if item["path"].endswith("index.html")]
    images = [item for item in files if item["kind"] == "image"]
    all_code = [item for item in files if item["kind"] == "code"]
    py_files = [item for item in all_code if item["path"].lower().endswith(".py")]
    code = py_files or all_code
    docs = [item for item in all_code
            if item["path"].lower().endswith((".md", ".txt", ".rst"))
            and "readme" not in item["name"].lower()]
    return {
        "task_id": task.id,
        "title": task.title,
        "workspace": str(workspace),
        "exists": workspace.is_dir(),
        "files": files,
        "preview": html[0]["path"] if html else "",
        "image": images[0]["path"] if images else "",
        "code": code[0]["path"] if code else "",
        "doc": docs[0]["path"] if docs else "",
        "runnable": _runnable(workspace),
        "counts": {"all": len(files), "image": len(images), "code": len(code)},
    }


def preview_file(root: Path, config: dict, task, store, rel: str,
                 project: Path | None = None) -> tuple[bytes, str]:
    workspace = workspace_for(root, config, task, store, project)
    safe = str(rel or "").replace("\\", "/").lstrip("/")
    if not safe or ".." in safe.split("/"):
        raise ValueError("非法预览路径")
    suffix = Path(safe).suffix.lower()
    if suffix not in WEB:
        raise ValueError("这个文件不能直接预览")
    target = workspace / safe
    if not target.is_file():
        raise ValueError("文件不存在")
    return target.read_bytes(), WEB[suffix]


def read_code(root: Path, config: dict, task, store, rel: str,
              project: Path | None = None) -> dict:
    workspace = workspace_for(root, config, task, store, project)
    safe = str(rel or "").replace("\\", "/").lstrip("/")
    if not safe or ".." in safe.split("/"):
        raise ValueError("非法文件路径")
    target = workspace / safe
    if not target.is_file():
        raise ValueError("文件不存在")
    if target.stat().st_size > 200_000:
        raise ValueError("文件太大，不在页面里展开")
    return {"path": safe, "content": target.read_text(encoding="utf-8",
                                                       errors="replace")}


def handle_action(root: Path, config: dict, store, base_url: str,
                  data: dict, project: Path | None = None) -> dict:
    """看作品 / 打开文件夹 / 取代码，三种动作合成一个入口。"""
    task = store.get(str(data.get("task_id", "")))
    action = str(data.get("action", "preview"))
    info = describe(root, config, task, store, project)
    if action == "reveal":
        import os

        if not Path(info["workspace"]).is_dir():
            raise ValueError("任务工作区/项目根都没有产物，无法打开")
        os.startfile(info["workspace"])  # noqa: S606 —— 打开资源管理器
        return {"workspace": info["workspace"]}
    if action == "code":
        rel = str(data.get("path") or info["code"])
        return read_code(root, config, task, store, rel, project)
    if action == "run":
        if not info["runnable"]:
            raise ValueError("这个任务没有找到可运行入口，可以打开文件夹看说明")
        import subprocess

        from ..core import runtime

        python = runtime.python_executable() or "python"
        if info["runnable"].startswith("-m "):
            args = [python, "-m", info["runnable"][3:]]
        else:
            args = [python, info["runnable"]]
        subprocess.Popen(args, cwd=info["workspace"],
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return {"command": " ".join(args), "workspace": info["workspace"]}
    entry = info["preview"] or info["image"]
    if not entry:
        raise ValueError("这个任务还没有可预览的成品")
    url = f"{base_url}/preview/{task.id}/{entry}"
    from ..core import desktop

    desktop.open_secondary(url)
    return {"url": url}
