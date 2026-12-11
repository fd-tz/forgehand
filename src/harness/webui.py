"""本地 Web UI（P3/P4）：项目文件编辑 + 任务面板 + 实时日志。
只监听 127.0.0.1，不引 CDN、不引前端框架。目的不是做完整 IDE，
而是把“打开一个已有项目 → 看文件 → 改文件 → 建任务/跑任务 → 看轨迹”
这条最短路径做成可用的本地界面。
安全边界：
- 所有文件 API 都限制在用户选定的项目目录内，拒绝绝对路径与 ..；
- 不提供执行任意 shell 的接口；任务仍走 RalphLoop 的沙箱与验收；
- API Key 不进入页面，也不写日志。
"""
from __future__ import annotations
import json
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from ..core import config as cfgmod
from ..core import shellmenu
from ..core.control import ControlChannel
from ..core import desktop, power
from . import (balance, capabilities, chat_api, desktop_notify, editor_api, events_api, largefile, limits_api, log_export, media, project_map, quick_api, recheck, review_log, trace, diff_api, chat_store, plugin_api, dsh_skills, webauth,
                workspace,
                dsh_compat,
                preflight,
                artifacts, picker, plugins_api, pycompletion, replay, resources, autopilot,
                runner, samples, ui_settings, versions)
from .diagnose import diagnose
from .loop import RalphLoop
from .tasks import Task, TaskStore, clean_rework_title as _clean_title
from .webui_page import PAGE
MAX_REWORK_PER_LINEAGE = 3
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache",
             ".mypy_cache", "node_modules", ".venv", "venv", ".agent_cache"}
MAX_READ = 16 * 1024 * 1024
MAX_WRITE = 16 * 1024 * 1024
LARGE_DOC = 1_500_000
class UIServer:
    """Web UI 的状态与 API 实现。"""
    def __init__(self, root: Path, config: dict[str, Any],
                 project: Path | None = None, port: int = 8787) -> None:
        self.root = Path(root).resolve()
        self.config = config
        # 相对 workspace 必须相对**应用根**解析：双击启动时工作目录可能是
        # System32 / 快捷方式里的别处，按 cwd 解析会指到不存在的目录。
        if project is None:
            project = workspace.initial_project(self.root)
        raw_project = Path(project or config.get("workspace") or ".")
        if not raw_project.is_absolute():
            raw_project = self.root / raw_project
        self.project = raw_project.resolve()
        self.auth_token = webauth.new_token()
        # FH-02: 正常 --ui（8787）和打包版强制鉴权；port=0 仅供测试。
        self.auth_required = bool(config.get("ui", {}).get("auth", True) and (getattr(sys, "frozen", False) or port != 0))
        self.port = port; self.lock = threading.Lock()
        self.runner: threading.Thread | None = None
        self.running = False
        self.current_task_id = ""
        self.last_result = ""
        self.autopilot_report: dict[str, Any] = {}
        self.server: ThreadingHTTPServer | None = None
        self.url = ""
        self.desktop_notify = bool(config.get("ui", {}).get("desktop_notifications", True))
        # 没配 Key 时 get_api_key() 会抛异常 —— 工作台必须能在"还没填 Key"
        # 的状态下打开（Key 就是在页面里填的），不能因为它起不来。
        try:
            self.key_configured = bool(cfgmod.get_api_key())
        except Exception:
            self.key_configured = False
        self.store = TaskStore(self.root / ".harness" / "tasks.json")
        # 启动时恢复上次进程留下的 in_progress，避免界面永远显示“运行中”。
        self.store.recover_in_progress("UI 启动恢复：上次进程中断")
        self.control = ControlChannel(self.root)
    # ---------- 文件 ----------
    def safe_path(self, rel: str) -> Path:
        text = str(rel or "").replace("\\", "/").strip()
        if text.startswith("/") or ".." in text.split("/"):
            raise ValueError("路径越界")
        target = (self.project / text).resolve()
        if self.project not in target.parents and target != self.project:
            raise ValueError("路径越界")
        return target
    def list_dir(self, rel: str = "") -> list[dict[str, Any]]:
        target = self.safe_path(rel)
        if not target.is_dir():
            raise ValueError("不是目录")
        entries = []
        for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if item.name in SKIP_DIRS:
                continue
            entries.append({"name": item.name,
                            "path": item.relative_to(self.project).as_posix(),
                            "is_dir": item.is_dir()})
        return entries
    def browse(self, path: str = "") -> dict[str, Any]:
        """只浏览当前项目内的目录；不再列盘符或任意绝对路径。"""
        target = self.safe_path(path) if path else self.project
        if not target.is_dir():
            raise ValueError(f"不是目录: {target}")
        current = "" if target == self.project else target.relative_to(self.project).as_posix()
        dirs = []
        try:
            for item in sorted(target.iterdir(), key=lambda p: p.name.lower()):
                if item.is_dir() and item.name not in SKIP_DIRS:
                    dirs.append({"name": item.name,
                                 "path": item.relative_to(self.project).as_posix()})
        except OSError as exc:
            raise ValueError(f"无法读取目录: {exc}") from exc
        parent = ""
        if target != self.project:
            parent = target.parent.relative_to(self.project).as_posix() or ""
        return {"current": current, "parent": parent, "dirs": dirs}
    def read_file(self, rel: str) -> str:
        target = self.safe_path(rel)
        if not target.is_file():
            raise ValueError("文件不存在")
        if target.stat().st_size > MAX_READ:
            raise ValueError("文件过大（>16MB），请用 CLI read_project 或分段查看")
        if target.suffix.lower() in {".png", ".jpg", ".gif", ".glb", ".stl", ".mp4"}:
            raise ValueError("二进制文件不能在编辑器里打开")
        return target.read_text(encoding="utf-8", errors="replace")
    def write_file(self, rel: str, content: str) -> None:
        first = str(rel or "").replace("\\", "/").lstrip("/").split("/", 1)[0]
        if first in (".harness", ".agent_cache", ".agent_logs", ".git",
                     ".worktrees", ".pytest_cache", ".ruff_cache"):
            raise ValueError(f"{first}/ 是内部状态，UI 不能直接写")
        if self.running:
            raise ValueError("Agent 正在运行，编辑区只读；请先暂停/强制停止")
        if len(content) > MAX_WRITE:
            raise ValueError("内容超过 16MB 上限")
        target = self.safe_path(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    def check_python(self, rel: str, content: str) -> dict[str, Any]:
        """本地语法诊断（毫秒级，不走模型）。"""
        if not rel.endswith(".py"):
            return {"ok": True}
        import ast
        try:
            ast.parse(content)
            return {"ok": True}
        except (SyntaxError, ValueError) as exc:
            return {"ok": False, "line": getattr(exc, "lineno", 0),
                    "message": getattr(exc, "msg", str(exc))}
    def open_window(self) -> str:
        """再开一个窗口看工作台。
        这个接口由 HTTP 处理线程调用，而 pywebview 必须在主线程启动，
        所以这里只走 app / browser 两档，不碰 WebView2 —— 真正的独立窗口
        在 `cmd_ui` 启动时由主线程打开（见 core/desktop.py）。
        """
        if not self.url:
            raise ValueError("工作台还没启动")
        return desktop.open_secondary(self.url)
    # ---------- 项目 / 任务 ----------
    def set_project(self, path: str) -> Path:
        """切换项目根 = **重建上下文**（任务库 / 控制通道 / 结果），不是改字符串。"""
        target = Path(path).expanduser().resolve()
        if not target.is_dir():
            raise ValueError(f"目录不存在: {target}")
        self.project = target
        self.store = TaskStore(self.root / ".harness" / "tasks.json")
        # 启动时恢复上次进程留下的 in_progress，避免界面永远显示“运行中”。
        self.store.recover_in_progress("UI 启动恢复：上次进程中断")
        self.control = ControlChannel(self.root)
        self.last_result = ""
        self.current_task_id = ""
        self._record_project_select(target)
        return target
    def _record_project_select(self, target: Path) -> None:
        events_api.record_project_select(self.root, target)
    def create_task(self, title: str, profile: str = "",
                    instruction: str = "") -> Task:
        title = title.strip()
        if not title:
            raise ValueError("标题不能为空")
        instruction = str(instruction or "").strip()[:2000] or title
        profile = str(profile or "").strip().lower()
        if profile in ("", "auto"):
            profile = ("writing" if any(k in title for k in
                       ("小说", "故事", "文章", "文案", "散文", "诗", "剧本"))
                       else "research" if any(k in title for k in ("调研", "研究", "分析报告"))
                       else "code")
        if profile not in ("code", "writing", "research"):
            profile = "code"
        acceptance = ({"commands": ["python -m pytest -q"],
                       "assert_points": ["（UI 新建任务，请补验收断言）"]}
                      if profile == "code" else
                      {"commands": [], "assert_points": ["按任务描述完成，内容完整"]})
        used = {t.id for t in self.store.tasks}
        n = len([t for t in self.store.tasks if t.id.startswith("UI-")]) + 1
        while f"UI-{n:03d}" in used:
            n += 1
        task_id = f"UI-{n:03d}"
        task = Task(task_id, title, instruction=instruction,
                    profile=profile, acceptance=acceptance)
        self.store.add(task)
        return task
    def rework_task(self, task_id: str, hint: str = "") -> str:
        """回炉重造：复制一个同名任务，作废旧任务，并立即运行新任务。
        为什么复制而不是原地 reset：任务只能改状态、不能删改描述；
        复制出新的 RW-* 任务既保留历史，又能真正从头再跑一遍。
        done 任务不 supersede（done 是终态），只新增一份重造任务。
        """
        with self.lock:
            if self.running:
                raise ValueError("已有任务在运行，等它结束再回炉")
            task = self.store.get(task_id)
            if task.status == "done":
                # done 是终态：不该再提供"回炉"（CHG-12 验收项）。
                raise ValueError(f"任务 {task_id} 已完成，不再提供回炉；"
                                 f"如需改实现请新建任务")
            if task.status == "failed_hard":
                raise ValueError(f"任务 {task_id} 的回炉链已熔断（failed_hard）。"
                                 f"请先看快照 / 病历单，再新建任务并补人工指令")
            reworks = self._lineage_retries(task)
            if reworks >= MAX_REWORK_PER_LINEAGE:
                raise ValueError(
                    f"这个任务已经回炉 {reworks} 次（上限 {MAX_REWORK_PER_LINEAGE}）。"
                    "请先看停止原因、手改代码或补充人工指令，不要继续盲目回炉")
            # 只重写选中的分支；选中根任务时整棵树都重写。
            subtree = [task]
            frontier = [task.id]
            while frontier:
                parent_id = frontier.pop(0)
                for item in self.store.tasks:
                    if item.parent == parent_id and item not in subtree:
                        subtree.append(item)
                        frontier.append(item.id)
            descendants = subtree[1:]
            existing = self.store.known_ids()
            index = 1
            while f"RW-{index:03d}" in existing:
                index += 1
            new_root_id = f"RW-{index:03d}"
            existing.add(new_root_id)
            id_map = {task.id: new_root_id}
            for pos, old in enumerate(descendants, 1):
                candidate = f"{new_root_id}-{pos}"
                while candidate in existing:
                    pos += 1
                    candidate = f"{new_root_id}-{pos}"
                id_map[old.id] = candidate
                existing.add(candidate)
            def clone(old: Task, new_id: str, parent: str | None,
                      status: str) -> Task:
                old_base = _clean_title(old.title)
                return Task(
                    new_id, f"回炉: {old_base}",
                    status=status, acceptance=dict(old.acceptance or {}),
                    depends_on=[id_map.get(dep, dep) for dep in old.depends_on],
                    parent=parent, assignee=old.assignee, profile=old.profile,
                    human_hint=(str(hint or "")[:500] if old is task
                                else old.human_hint),
                    # 回炉计数跟着链走（跨父/子任务共享），断点/重启都不清零。
                    retry_count=reworks + 1,
                )
            remakes = [clone(task, new_root_id,
                             None if task.parent is None else task.parent,
                             "in_progress" if descendants else "pending")]
            for old in descendants:
                remakes.append(clone(old, id_map[old.id],
                                     id_map.get(old.parent or "", old.parent),
                                     "pending"))
            for item in remakes:
                self.store.add(item)
            for old in subtree:
                if old.status == "done":
                    continue
                try:
                    self.store.change_status(
                        old.id, "superseded",
                        note=f"回炉重造，替代任务 {id_map[old.id]}",
                        human_confirmed=True)
                except Exception:
                    pass
        mode = ("pipeline" if descendants else
                ("auto" if task.parent is None else "run"))
        self.start_run(new_root_id, mode)
        return new_root_id
    def _lineage_retries(self, task: Task) -> int:
        """这条回炉链已经重造几次：按链 ID + retry_count 累计（CHG-12）。
        旧数据没有 retry_count，退回按「回炉:」标题前缀数 —— 两种口径
        取较大值，避免升级后计数突然从 2 掉回 0 又放开一轮。
        """
        chain = task.parent or task.id
        history = self.store.tasks + self.store.archived()
        counts = [int(getattr(item, "retry_count", 0) or 0)
                  for item in history if item.id == chain or item.parent == chain]
        by_field = max(counts) if counts else 0
        base = _clean_title(task.title)
        by_title = sum(1 for item in history
                       if item.title.startswith("回炉:")
                       and _clean_title(item.title) == base)
        return max(by_field, by_title)
    def diagnose_task(self, task_id: str) -> dict[str, Any]:
        task = self.store.get(task_id)
        return dict(diagnose(task), task_id=task.id, title=task.title)
    def set_key(self, key: str) -> str:
        """保存 Key；只返回存储方式，不回显 Key，也不写日志。"""
        text = str(key or "").strip()
        if not text:
            raise ValueError("Key 不能为空")
        if len(text) > 512 or any(ord(ch) > 127 for ch in text):
            raise ValueError("Key 必须是 ASCII 字符")
        storage = cfgmod.set_api_key(text)
        self.key_configured = True
        return storage
    def export_outputs(self, task_id: str) -> dict[str, Any]:
        """把任务产物复制到桌面：写作/研究只导文档，代码任务导项目工作区。"""
        task = self.store.get(task_id)
        from ..core import export as export_mod
        if task.profile in ("writing", "research"):
            # 写作产物在任务自己的工作区（.worktrees/<任务>），不在 UI 项目根。
            workspace = artifacts.workspace_for(self.root, self.config,
                                                task, self.store, self.project)
            # 只认产物目录（docs/stories/outputs/output），不要把应用根里的
            # 使用说明/版本文件当作品导出。
            allowed = {"docs", "stories", "outputs", "output"}
            # 只有“任务工作区就是应用根”时才收窄目录；任务自己的 worktree
            # 允许根目录直接放 draft.md 之类的产物。
            narrow = (workspace == self.project
                      and (self.project / "Forgehand.exe").is_file())
            docs = []
            if workspace.is_dir():
                for item in workspace.rglob("*"):
                    if not item.is_file() or item.suffix.lower() not in (".md", ".txt"):
                        continue
                    rel_parts = item.relative_to(workspace).parts
                    if narrow and rel_parts and rel_parts[0] not in allowed:
                        continue
                    if item.name.lower() in ("readme.md", "readme.txt"):
                        continue
                    docs.append((item, workspace))
            if not docs:
                for folder in ("stories", "outputs", "output"):
                    base = self.project / folder
                    if base.is_dir():
                        docs.extend((p, base) for p in base.rglob("*")
                                    if p.is_file()
                                    and p.suffix.lower() in (".md", ".txt")
                                    and p.name.lower() not in ("readme.md", "readme.txt"))
            if not docs:
                docs = [(p, self.project) for p in self.project.glob("*.md")
                        if p.name.lower() not in ("readme.md", "readme.txt")]
            if not docs:
                raise ValueError("任务工作区里没有找到可导出的 .md/.txt 产物")
            desktop = export_mod.detect_desktop()
            if desktop is None:
                raise ValueError("未探测到桌面目录")
            safe = "".join(ch for ch in task.title
                           if ch not in '\\/:*?"<>|&%^')[:40].strip()
            target = desktop / "FORGEHAND_成果" / f"{task.id}-{safe}"
            if target.exists():
                shutil.rmtree(target)
            for source, base in docs:
                rel = source.relative_to(self.project) if self.project in source.parents                     else source.relative_to(base)
                dest = target / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
            return {"target": str(target), "files": len(docs)}
        # 代码任务：优先用任务自己的 worktree；UI 直开项目时用项目根。
        workspace = artifacts.workspace_for(self.root, self.config, task, self.store, self.project)
        if not workspace.is_dir() or not any(workspace.iterdir()):
            workspace = self.project
        result = export_mod.export_to_desktop(
            workspace=workspace, task_id=task.id, title=task.title,
            desktop_dir=str((self.config.get("export") or {}).get("desktop_dir", "")),
        )
        if not result.ok:
            raise ValueError(result.message or "导出失败")
        return {"target": result.target, "files": result.file_count}
    def delete_task(self, task_id: str) -> int:
        """UI 删除：归档任务及其子任务，不真正丢历史。"""
        with self.lock:
            if self.running and (self.current_task_id == "*"
                                 or task_id == self.current_task_id):
                raise ValueError("这个任务正在运行；先点“强制停止”，再删除")
            removed = self.store.archive([task_id])
            self.store = TaskStore(self.root / ".harness" / "tasks.json")
            return removed
    def add_hint(self, task_id: str, hint: str) -> None:
        """给任务追加人工指令；正在跑时同时塞进控制通道，下一步生效。"""
        text = str(hint or "").strip()
        if not text:
            raise ValueError("指令不能为空")
        task = self.store.get(task_id)
        merged = (task.human_hint + "\n" + text).strip()
        task.human_hint = merged[:1000]
        task.hint_count = int(getattr(task, "hint_count", 0) or 0) + 1
        self.store.save()
        if self.running:
            self.control.add_instruction(text)
    def start_run(self, task_id: str = "", mode: str = "run") -> None:
        with self.lock:
            if self.running:
                raise ValueError("已有任务在运行")
            if mode == "recover" and task_id:
                task = self.store.get(task_id)
                if task.status == "in_progress":
                    self.store.change_status(task.id, "pending",
                                             note="UI 恢复：上次进程中断时留下的 in_progress")
                    mode = "run"
                elif task.status == "blocked" and task.can_resume:
                    # 详情卡可能是旧的 in_progress；按服务端真实状态走 resume。
                    mode = "resume"
                elif task.status == "pending":
                    mode = "run"
                else:
                    raise ValueError(
                        f"任务 {task_id} 当前是 {task.status}，不能直接续跑；"
                        "请按停止原因修改后回炉重造")
            if mode == "split" and task_id:
                # 显式拆分：blocked/pending 的根任务先回到 in_progress，
                # 再让 Planner 产出子任务并串行执行。
                task = self.store.get(task_id)
                if task.status in ("blocked", "pending"):
                    self.store.change_status(task.id, "in_progress",
                                             note="人工选择拆分任务，交给 Planner")
                mode = "pipeline"
            if mode == "auto" and task_id:
                # UI 的“运行”默认先拆分根任务；子任务不再重复进入 Planner。
                task = self.store.get(task_id)
                mode = "pipeline" if task.parent is None else "run"
            if mode in ("all", "autopilot"):
                self.store.recover_in_progress("UI 连续跑前恢复中断任务")
            if mode == "run" and task_id:
                task = self.store.get(task_id)
                if task.status != "pending":
                    raise ValueError(f"只有 pending 任务能运行，{task_id} 当前是 {task.status}")
            preflight.guard(self.store, self.project, task_id, mode)
            self.control.set_paused(False)
            self.control.set_stopped(False)
            key = cfgmod.get_api_key()
            conf = json.loads(json.dumps(self.config))
            conf["workspace"] = str(self.project)
            conf["workspace_direct"] = True
            loop = RalphLoop(conf, self.root, key)
            self.running = True
            self.current_task_id = ("*" if mode in ("all", "pipeline", "split", "autopilot")
                                    else (task_id or ""))
        def work() -> None:
            try:
                if mode == "resume":
                    result = loop.resume(task_id or None)
                elif mode == "pipeline":
                    loop.run_pipeline(task_id)
                    result = None
                elif mode == "autopilot":
                    cfg = self.config.get("autopilot") or {}
                    with power.keep_awake(): self.autopilot_report = autopilot.run(self, loop, float(cfg.get("hours", 8)), int(cfg.get("max_tasks", 20)))
                    result = None; self.last_result = "挂机结束：" + str(self.autopilot_report.get("reason", ""))
                elif mode == "all":
                    results = []
                    for _ in range(20):
                        pending = loop.tasks.next_pending()
                        if pending is None:
                            break
                        if pending.parent is None:
                            results.extend(loop.run_pipeline(pending.id))
                        else:
                            results.append(loop.run_next())
                        if results and not results[-1].ok:
                            break
                    result = results[-1] if results else None
                elif task_id:
                    task = loop.tasks.get(task_id)
                    if task.status == "pending":
                        loop.tasks.change_status(task.id, "in_progress")
                    result = loop._execute_task(task)
                else:
                    result = loop.run_next()
                self.last_result = getattr(result, "summary", "done") if result else "done"
            except Exception as exc:      # UI 必须活下来
                self.last_result = f"{type(exc).__name__}: {exc}"
            finally:
                self.running = False
                self.current_task_id = ""
                if self.desktop_notify:
                    try:
                        stopped = ([loop.tasks.get(task_id)] if task_id
                                   else [t for t in loop.tasks.tasks if t.status == "blocked"])
                        for task in stopped:
                            if task and task.status == "blocked":
                                info = diagnose(task)
                                if task.can_resume:
                                    tid = task.id
                                    desktop_notify.confirm_task(
                                        task.id, task.title, info.get("reason", ""),
                                        info.get("action", ""),
                                        lambda tid=tid: self.start_run(tid, "resume"),
                                        info.get("last_error", ""))
                                else:
                                    desktop_notify.notify_task(
                                        task.id, task.title, info.get("reason", ""),
                                        info.get("action", ""), info.get("last_error", ""))
                                break
                    except Exception:
                        pass
                try:
                    done = ([loop.tasks.get(task_id)] if task_id else [])
                    if any(t.status == "done"
                           and (t.parent is None or t.profile in ("writing", "research"))
                           for t in done):
                        self.export_outputs(task_id)
                except Exception:
                    pass        # 导出失败不改变“任务已完成”
        self.runner = threading.Thread(target=work, daemon=True)
        self.runner.start()
    def state(self) -> dict[str, Any]:
        return events_api.state(self)
    def logs(self, after: float = 0.0) -> list[dict[str, Any]]:
        return events_api.logs(self.root, after)
    def events(self, task_id: str = "", after_seq: int = 0) -> dict[str, Any]:
        task = task_id or self.current_task_id
        if not task and self.store.tasks:
            task = self.store.tasks[-1].id
        return events_api.stream(self.root, self.project, task, after_seq)
    def static_file(self, rel: str) -> tuple[bytes, str]:
        return media.static_file(self.root, rel)
    # ---------- 编辑器侧：补全 / 修复建议（实现见 editor_api.py） ----------
    def complete(self, prefix: str, suffix: str = "", path: str = "") -> dict[str, Any]:
        return editor_api.complete(self.config, prefix, suffix, path)
    def assist(self, mode: str, code: str, path: str = "",
               diagnostics: str = "", line: int = 0) -> dict[str, Any]:
        return editor_api.assist(self.config, mode, code, path, diagnostics, line)
    def raw_file(self, rel: str) -> tuple[bytes, str]:
        """素材预览：只读 assets/ 下的图片，限 2MB。"""
        return media.raw_file(self.project, self.safe_path(rel))
    def handle_control(self, action: str, text: str = "") -> None:
        if action == "pause":
            self.control.set_paused(True)
        elif action == "continue":
            self.control.set_paused(False)
        elif action == "stop":
            self.control.set_paused(False)
            self.control.set_stopped(True)
        elif action == "instruct":
            self.control.add_instruction(text)
        else:
            raise ValueError("未知控制动作")
    # ---------- HTTP ----------
    def handler(self):
        outer = self
        class Handler(BaseHTTPRequestHandler):
            def end_headers(self) -> None: webauth.security_headers(self); super().end_headers()
            def _json(self, data: Any, status: int = 200) -> None:
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8"); self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body)
            def _read_json(self) -> dict:
                if outer.auth_required and "application/json" not in self.headers.get("Content-Type", ""):
                    raise ValueError("Content-Type 必须是 application/json")
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8"))
                except ValueError as exc:
                    raise ValueError("请求体不是 JSON") from exc
                return data if isinstance(data, dict) else {}
            def _authorized(self) -> bool:
                return webauth.authorized(self.headers, self.server.server_address,
                                          outer.auth_token, outer.auth_required, self.command)
            def do_GET(self) -> None:      # noqa: N802
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if (parsed.path.startswith("/api/") or parsed.path.startswith("/preview/")) and not self._authorized():
                    self._json({"error": "unauthorized"}, 403); return
                try:
                    if parsed.path == "/":
                        body = PAGE.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Set-Cookie", webauth.cookie(outer.auth_token))
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    elif parsed.path == "/api/state": self._json(outer.state())
                    elif parsed.path == "/api/pylib":
                        mod = query.get("module", [""])[0]
                        self._json({"ok": True, "modules": pycompletion.modules(),
                                    "attrs": pycompletion.attrs(mod) if mod else []})
                    elif parsed.path == "/api/plugin-doc": self._json({"ok": True, "text": pycompletion.guide()})
                    elif parsed.path == "/api/replay": self._json({"ok": True, **replay.build(outer.root, query.get("task_id", [""])[0])})
                    elif parsed.path == "/api/versions": self._json({"ok": True, "versions": versions.listing(outer.root, query.get("task_id", [""])[0])})
                    elif parsed.path == "/api/snippets":
                        lang = query.get("lang", [""])[0]
                        self._json({"ok": True, "language": lang,
                                    "snippets": resources.snippets(outer.root, lang)})
                    elif parsed.path == "/api/artifacts": task = outer.store.get(query.get("task_id", [""])[0]); self._json(artifacts.describe(outer.root, outer.config, task, outer.store, outer.project))
                    elif parsed.path.startswith("/preview/"):
                        parts = parsed.path[9:].split("/", 1)
                        task = outer.store.get(parts[0])
                        body, content_type = artifacts.preview_file(
                            outer.root, outer.config, task, outer.store,
                            parts[1] if len(parts) > 1 else "", outer.project)
                        self.send_response(200)
                        self.send_header("Content-Type", content_type)
                        self.send_header("Content-Disposition", 'attachment; filename="preview.html"' if content_type.startswith("text/html") else "inline")
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(body)
                    elif parsed.path == "/api/samples": self._json({"ok": True, "samples": samples.listing()})
                    elif parsed.path.startswith("/samples/"):
                        parts = parsed.path[9:].split("/", 1)
                        body, content_type = samples.file(parts[0],
                                                           parts[1] if len(parts) > 1 else "")
                        self.send_response(200)
                        self.send_header("Content-Type", content_type)
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(body)
                    elif parsed.path == "/api/resources": self._json(resources.handle(outer.root))
                    elif parsed.path == "/api/task-summary": self._json(chat_api.summary(outer, query.get("task_id", [""])[0]))
                    elif parsed.path == "/api/trace": self._json({"steps": trace.load(outer.root, query.get("task_id", [""])[0])})
                    elif parsed.path in ("/api/quick-open", "/api/search", "/api/outline"): self._json(quick_api.handle(outer, parsed.path, query))
                    elif parsed.path == "/api/project-map": info = project_map.scan(outer.project); self._json({"info": info, "markdown": project_map.markdown(info)})
                    elif parsed.path == "/api/review": self._json({"review": review_log.load(outer.root, query.get("task_id", [""])[0])})
                    elif parsed.path == "/api/chats": self._json({"chats": chat_store.listing(outer.root)})
                    elif parsed.path == "/api/dsh-skills": self._json({"skills": dsh_skills.listing(outer.root)})
                    elif parsed.path.startswith("/api/plugin-"): self._json(plugin_api.handle_get(outer, parsed.path, query))
                    elif parsed.path == "/api/chat/history": self._json({"chat": chat_store.load(outer.root, query.get("chat_id", [""])[0])})
                    elif parsed.path == "/api/diff": self._json(diff_api.show(outer, query.get("task_id", [""])[0]))
                    elif parsed.path == "/api/dsh": self._json(dsh_compat.scan(outer.project))
                    elif parsed.path == "/api/capabilities": self._json(capabilities.build(outer.root, outer.config))
                    elif parsed.path == "/api/i18n": self._json({"i18n": ui_settings.i18n_info(outer)})
                    elif parsed.path == "/api/model": self._json({"model": ui_settings.model_info(outer)})
                    elif parsed.path == "/api/limits": self._json({"ok": True, "limits": limits_api.current(outer.config), "fields": limits_api.describe()})
                    elif parsed.path == "/api/files": self._json({"entries": outer.list_dir(query.get("path", [""])[0])})
                    elif parsed.path == "/api/browse":
                        self._json(outer.browse(query.get("path", [""])[0]))
                    elif parsed.path == "/api/diagnose":
                        self._json(outer.diagnose_task(query.get("task_id", [""])[0]))
                    elif parsed.path == "/api/fileinfo":
                        self._json(largefile.info(outer, query.get("path", [""])[0]))
                    elif parsed.path == "/api/filewindow":
                        self._json(largefile.window(
                            outer, query.get("path", [""])[0],
                            int(query.get("start", ["1"])[0] or 1),
                            int(query.get("end", ["0"])[0] or 0),
                            query.get("version", [""])[0]))
                    elif parsed.path == "/api/file":
                        content = outer.read_file(query.get("path", [""])[0])
                        self._json({"content": content, "size": len(content),
                                    "large": len(content) > LARGE_DOC})
                    elif parsed.path == "/api/logs":
                        after = float(query.get("after", ["0"])[0] or 0)
                        events = outer.logs(after)
                        for event in events:
                            event["time"] = time.strftime(
                                "%H:%M:%S", time.localtime(float(event.get("ts", 0))))
                        self._json({"events": events})
                    elif parsed.path == "/api/events":
                        task_id = query.get("task_id", [""])[0]
                        after = int(query.get("after", ["0"])[0] or 0)
                        self._json(outer.events(task_id, after))
                    elif parsed.path == "/api/raw":
                        body, content_type = outer.raw_file(
                            query.get("path", [""])[0])
                        self.send_response(200)
                        self.send_header("Content-Type", content_type)
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(body)
                    elif parsed.path == "/api/hero": body, ctype = media.hero_bytes(outer.root, query.get("theme", [""])[0]); self.send_response(200); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "max-age=86400"); self.end_headers(); self.wfile.write(body)
                    elif parsed.path == "/api/icon":
                        body, content_type = media.icon_bytes(outer.root)
                        self.send_response(200)
                        self.send_header("Content-Type", content_type)
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "max-age=86400")
                        self.end_headers()
                        self.wfile.write(body)
                    elif parsed.path.startswith("/static/"):
                        body, content_type = outer.static_file(parsed.path[8:])
                        self.send_response(200)
                        self.send_header("Content-Type", content_type)
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "max-age=86400")
                        self.end_headers()
                        self.wfile.write(body)
                    else:
                        self._json({"error": "not found"}, 404)
                except (ValueError, OSError, RuntimeError) as exc:
                    self._json({"error": str(exc)}, 400)
                except Exception as exc: (getattr(outer, "logger", None) and outer.logger.info("ui_error", f"{type(exc).__name__}: {exc}")); self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)
                except Exception as exc: (getattr(outer, "logger", None) and outer.logger.info("ui_error", f"{type(exc).__name__}: {exc}")); self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)
            def do_POST(self) -> None:     # noqa: N802
                if not self._authorized():
                    self._json({"error": "unauthorized"}, 403); return
                try:
                    data = self._read_json()
                    if self.path == "/api/project":
                        outer.set_project(str(data.get("path", "")))
                        self._json({"ok": True, "project": str(outer.project)})
                    elif self.path == "/api/file":
                        outer.write_file(str(data.get("path", "")),
                                         str(data.get("content", "")))
                        self._json({"ok": True})
                    elif self.path == "/api/tasks":
                        task = outer.create_task(str(data.get("title", "")),
                                                 str(data.get("profile", "")),
                                                 str(data.get("instruction", "")))
                        self._json({"ok": True, "id": task.id, "profile": task.profile})
                    elif self.path == "/api/run": outer.start_run(str(data.get("task_id", "")), str(data.get("mode", "run"))); self._json({"ok": True})
                    elif self.path == "/api/rework": new_id = outer.rework_task(str(data.get("task_id", "")), str(data.get("hint", ""))); self._json({"ok": True, "id": new_id})
                    elif self.path == "/api/hint": outer.add_hint(str(data.get("task_id", "")), str(data.get("hint", ""))); self._json({"ok": True})
                    elif self.path == "/api/delete": self._json({"ok": True, "removed": outer.delete_task(str(data.get("task_id", "")))})
                    elif self.path == "/api/followup": self._json(chat_api.followup(outer, str(data.get("task_id", "")), str(data.get("instruction", ""))))
                    elif self.path == "/api/recheck": self._json(recheck.recheck(outer, str(data.get("task_id", ""))))
                    elif self.path == "/api/diff-reject": self._json(diff_api.reject(outer, str(data.get("task_id", ""))))
                    elif self.path == "/api/chats": self._json({"ok": True, **chat_store.create(outer.root, str(data.get("title", "新对话")))})
                    elif self.path == "/api/dsh-skill-install": self._json({"ok": True, **dsh_skills.install(outer.root, str(data.get("path", "")))})
                    elif self.path == "/api/dsh-skill-remove": self._json({"ok": True, "removed": dsh_skills.remove(outer.root, str(data.get("id", "")))})
                    elif self.path.startswith("/api/plugin-"): self._json(plugin_api.handle_post(outer, self.path, data))
                    elif self.path == "/api/chat": self._json({"ok": True, **(chat_api.session_reply(outer, str(data["chat_id"]), str(data.get("message", ""))) if data.get("chat_id") else chat_api.reply(outer, str(data.get("task_id", "")), str(data.get("message", "")), data.get("history") or [], data.get("skills") or []))})
                    elif self.path == "/api/shell-menu": self._json(shellmenu.action(str(data.get("action", "status"))))
                    elif self.path == "/api/balance": self._json(balance.status(outer, str(data.get("task_id", ""))))
                    elif self.path == "/api/lang": self._json({"ok": True, "i18n": ui_settings.save_lang(outer, str(data.get("code", "")))})
                    elif self.path == "/api/model": self._json({"ok": True, "model": ui_settings.save_model(outer, data)})
                    elif self.path == "/api/key": storage = outer.set_key(str(data.get("key", ""))); self._json({"ok": True, "storage": storage})
                    elif self.path == "/api/export-logs": self._json({"ok": True, **log_export.export(outer.root, outer.config)})
                    elif self.path == "/api/export": result = outer.export_outputs(str(data.get("task_id", ""))); self._json({"ok": True, **result})
                    elif self.path == "/api/check": self._json(outer.check_python(str(data.get("path", "")), str(data.get("content", ""))))
                    elif self.path == "/api/window": self._json({"ok": True, "url": outer.open_window()})
                    elif self.path == "/api/complete": self._json(outer.complete(str(data.get("prefix", "")), str(data.get("suffix", "")), str(data.get("path", ""))))
                    elif self.path == "/api/assist": self._json(outer.assist(str(data.get("mode", "explain")), str(data.get("code", "")), str(data.get("path", "")), str(data.get("diagnostics", "")), int(data.get("line") or 0)))
                    elif self.path == "/api/exec" and str(data.get("confirm", "")) != "yes": self._json({"error": "运行需要二次确认"}, 400)
                    elif self.path == "/api/exec": self._json({"ok": True, **runner.run_route(outer.project, str(data.get("path", "")), str(data.get("mode", "file")))})
                    elif self.path == "/api/pick-folder": self._json({"ok": True, "path": picker.folder(picker.safe_initial(str(data.get("path", ""))))})
                    elif self.path == "/api/pick-file":
                        chosen = picker.file(str(data.get("path", "")))
                        rel = ""
                        if chosen:
                            rel = Path(chosen).resolve().relative_to(
                                outer.project).as_posix()
                        self._json({"ok": True, "path": rel})
                    elif self.path == "/api/welcome": outer.config.setdefault("ui", {})["welcome_seen"] = True; cfgmod.save_config(outer.config); self._json({"ok": True})
                    elif self.path == "/api/plugin": self._json({"ok": True, **plugins_api.handle(outer, data)})
                    elif self.path == "/api/rollback":
                        task = outer.store.get(str(data.get("task_id", "")))
                        ws = artifacts.workspace_for(outer.root, outer.config, task, outer.store)
                        self._json({"ok": True, "restored": versions.rollback(
                            outer.root, task.id, ws, int(data.get("version", 0)))})
                    elif self.path == "/api/artifact": self._json({"ok": True, **artifacts.handle_action(outer.root, outer.config, outer.store, outer.url, data, outer.project)})
                    elif self.path == "/api/sample-open":
                        sid = str(data.get("id", ""))
                        entry = "index.html"
                        for item in samples.listing():
                            if item["id"] == sid:
                                entry = item["entry"]
                        url = f"{outer.url}/samples/{sid}/{entry}"
                        desktop.open_secondary(url)
                        self._json({"ok": True, "url": url})
                    elif self.path == "/api/resources":
                        self._json(resources.handle(outer.root, data,
                                                    str(data.get("action", "list"))))
                    elif self.path == "/api/limits": self._json({"ok": True, "limits": limits_api.save(outer.config, data)})
                    elif self.path == "/api/control":
                        outer.handle_control(str(data.get("action", "")),
                                             str(data.get("text", "")))
                        self._json({"ok": True})
                    else:
                        self._json({"error": "not found"}, 404)
                except (ValueError, OSError, RuntimeError) as exc:
                    self._json({"error": str(exc)}, 400)
                except Exception as exc: (getattr(outer, "logger", None) and outer.logger.info("ui_error", f"{type(exc).__name__}: {exc}")); self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)
                except Exception as exc: (getattr(outer, "logger", None) and outer.logger.info("ui_error", f"{type(exc).__name__}: {exc}")); self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)
            def log_message(self, *args: Any) -> None:
                return
        return Handler
    def start(self, host: str = "127.0.0.1") -> str:
        class OneServer(ThreadingHTTPServer):
            allow_reuse_address = False
        last_error: OSError | None = None
        for candidate in range(self.port, self.port + 20):
            try:
                self.server = OneServer((host, candidate), self.handler())
                break
            except OSError as exc:
                last_error = exc
        if self.server is None:
            raise OSError(f"端口 {self.port}-{self.port + 19} 都被占用") from last_error
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.url = f"http://{host}:{self.server.server_address[1]}"
        return self.url
    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
