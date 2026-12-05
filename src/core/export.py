"""成果导出：把工作区成果复制（不是移动）到桌面展示区。

为什么是复制而不是移动/直接把工作区设在桌面：
    工作区必须是隔离目录，沙箱的路径白名单才不会覆盖到桌面上的其它文件
    （别的项目、私人文档）。把 workspace 直接设到桌面，等于前面所有的
    路径穿越拦截全部作废。复制能同时满足"用户看得见"和"沙箱有边界"。

为什么任务 DONE 才导出：
    失败的任务导出半成品只会误导 —— 用户打开发现跑不起来，
    反而以为工具坏了。只导出真正通过验收的。

导出内容是快照：同名目录会覆盖，不保留历史版本（P3 再做版本化）。
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

SKIP_FILES = {"version.txt", "使用说明.txt", "Forgehand.exe", "uninstall.cmd",
              "config.json", "config.example.json"}
SKIP_DIRS = {".git", ".agent_cache", ".agent_logs", "__pycache__", "node_modules", ".worktrees",
             ".harness", ".venv", "venv", ".pytest_cache", ".ruff_cache",
             ".mypy_cache", ".idea", ".vscode"}
MAX_FILES = 500          # 兜底：防止误把整个仓库拷过去


class ExportError(RuntimeError):
    """导出失败。导出失败不应中断主流程，调用方会降级为提示。"""


def detect_desktop() -> Path | None:
    """探测桌面目录，跨平台。

    Windows 常见三种情况都要照顾：
        1. %USERPROFILE%\\Desktop（本地）
        2. %OneDrive%\\Desktop（重定向到 OneDrive，很多机器是这种）
        3. 用户改了位置 —— 注册表 Shell Folders 才是准的，但读注册表要 winreg，
           这里取前两种 + 注册表兜底（失败就返回 None，不硬猜）
    """
    home = Path.home()

    if os.name == "nt":
        candidates: list[Path] = []
        onedrive = os.environ.get("OneDrive")
        if onedrive:
            candidates.append(Path(onedrive) / "Desktop")
        userprofile = os.environ.get("USERPROFILE")
        if userprofile:
            candidates.append(Path(userprofile) / "Desktop")
        candidates.append(home / "Desktop")
        candidates.append(home / "OneDrive" / "Desktop")

        # 注册表兜底：用户可能把桌面改到别处
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders")
            value, _ = winreg.QueryValueEx(key, "Desktop")
            winreg.CloseKey(key)
            if value:
                candidates.insert(0, Path(value))
        except Exception:
            pass        # 读不到就用前面的候选，不硬猜

        for path in candidates:
            try:
                if path.is_dir():
                    return path
            except OSError:
                continue
        return None

    # Linux / macOS：XDG_DESKTOP_DIR 或 ~/Desktop
    xdg = os.environ.get("XDG_DESKTOP_DIR")
    if xdg and Path(xdg).is_dir():
        return Path(xdg)
    desktop = home / "Desktop"
    return desktop if desktop.is_dir() else home


@dataclass
class ExportResult:
    """导出结果。"""
    ok: bool
    target: str = ""
    file_count: int = 0
    message: str = ""


def export_to_desktop(workspace: Path, task_id: str, title: str,
                      desktop_dir: str = "", verify_output: str = "") -> ExportResult:
    """把工作区成果复制到桌面展示区。

    返回 ExportResult；任何异常都转成 ok=False 而不抛出 ——
    导出是锦上添花，失败不该让已经完成的任务看起来像失败了。
    """
    try:
        workspace = Path(workspace).resolve()
        if not workspace.is_dir():
            return ExportResult(False, message=f"工作区不存在: {workspace}")

        desktop = Path(desktop_dir).resolve() if desktop_dir else detect_desktop()
        if desktop is None:
            return ExportResult(False, message="未探测到桌面目录，可在 config.json 的 export.desktop_dir 指定")

        # 目录名带任务 ID 与标题，让人一眼看出是什么
        # & % ^ 在 cmd 里有特殊含义；标题里常见（如 python&pygame），
        # 留在桌面目录名里会让用户复制路径时踩坑，一并清掉。
        safe_title = "".join(ch for ch in title
                             if ch not in '\\/:*?"<>|&%^')[:40].strip()
        folder_name = f"{task_id}-{safe_title}" if safe_title else task_id
        target = desktop / "FORGEHAND_成果" / folder_name

        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)

        count = 0
        for dirpath, dirnames, filenames in os.walk(workspace):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            rel_dir = Path(dirpath).relative_to(workspace)
            for name in filenames:
                if name in SKIP_FILES:
                    continue
                if count >= MAX_FILES:
                    break
                src = Path(dirpath) / name
                dst = target / rel_dir / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                count += 1

        if count == 0:
            # 连空父目录一起清掉，别在桌面留下一个空的 FORGEHAND_成果
            shutil.rmtree(target, ignore_errors=True)
            parent = target.parent
            try:
                if parent.is_dir() and not any(parent.iterdir()):
                    parent.rmdir()
            except OSError:
                pass
            return ExportResult(False, message="工作区没有可导出的文件")

        _write_readme(target, task_id, title, verify_output)
        ensure_launcher(target)
        return ExportResult(True, target=str(target), file_count=count,
                           message=f"已导出 {count} 个文件")
    except Exception as exc:      # 导出失败不中断主流程
        return ExportResult(False, message=f"导出失败: {type(exc).__name__}: {exc}")


def ensure_launcher(target: Path, docs_only: bool = False) -> Path:
    """确保导出目录有一键启动 .bat；优先真正运行作品，README 只是最后兜底。"""
    target = Path(target)
    out = target / "一键启动.bat"
    if out.is_file():
        return out
    existing = [p for p in target.glob("*.bat") if p.name != out.name]
    if existing:
        shutil.copy2(existing[0], out)
        return out
    if docs_only:
        body = ("@echo off\r\n"
                "cd /d \"%~dp0\"\r\n"
                "start \"\" \"%~dp0\"\r\n")
    else:
        body = ("@echo off\r\n"
                "setlocal\r\n"
                "cd /d \"%~dp0\"\r\n"
                "set \"PY=python\"\r\n"
                "where python >nul 2>nul\r\n"
                "if errorlevel 1 set \"PY=py -3\"\r\n"
                "if exist \"index.html\" (\r\n"
                "  start \"\" \"index.html\"\r\n"
                "  goto :end\r\n"
                ")\r\n"
                "for /d %%D in (*) do if exist \"%%D\\__main__.py\" (\r\n"
                "  %PY% -m %%D\r\n"
                "  if errorlevel 1 pause\r\n"
                "  goto :end\r\n"
                ")\r\n"
                "if exist \"src\\main.py\" (\r\n"
                "  %PY% -m src.main\r\n"
                "  if errorlevel 1 %PY% \"src\\main.py\"\r\n"
                "  if errorlevel 1 pause\r\n"
                "  goto :end\r\n"
                ")\r\n"
                "if exist \"main.py\" (\r\n"
                "  %PY% \"main.py\"\r\n"
                "  if errorlevel 1 pause\r\n"
                "  goto :end\r\n"
                ")\r\n"
                "if exist \"app.py\" (\r\n"
                "  %PY% \"app.py\"\r\n"
                "  if errorlevel 1 pause\r\n"
                "  goto :end\r\n"
                ")\r\n"
                "if exist \"run.py\" (\r\n"
                "  %PY% \"run.py\"\r\n"
                "  if errorlevel 1 pause\r\n"
                "  goto :end\r\n"
                ")\r\n"
                "echo 没有找到可运行入口，打开 README 看说明。\r\n"
                "if exist \"README.md\" start \"\" \"README.md\"\r\n"
                ":end\r\n")
    out.write_text(body, encoding="gbk", errors="replace")
    return out

def _write_readme(target: Path, task_id: str, title: str, verify_output: str) -> None:
    """写一份 README，说明这是什么、怎么跑。

    面向"不懂编程的创作者"：给可复制的命令，而不是让他们猜。
    """
    body = [
        f"# {task_id} · {title}",
        "",
        "由 Forgehand（锻匠）自动生成，已通过验收。",
        "",
        "## 怎么运行",
        "",
        "在本目录打开终端，执行：",
        "",
        "```",
        "python -m pytest tests/ -q",
        "```",
        "",
        "## 验收输出",
        "",
        "```",
        (verify_output or "（无）").strip()[:1500],
        "```",
        "",
        "> 这是桌面展示区的**只读副本**，真正的隔离工作区在项目目录的 .worktrees/ 下。",
        "> 在这里改动不会被 Agent 看到。",
    ]
    (target / "README.md").write_text("\n".join(body), encoding="utf-8")
