"""锻匠安装向导：单文件、免管理员、按步骤安装。

为什么自己写而不是用 Inno/NSIS：
- 目标机器不保证装了打包工具，交付物必须是**一个 exe**；
- 只需要"复制 + 快捷方式 + 卸载项"，Tkinter 足够，还能把安装包
  和主程序一起塞进同一个 PyInstaller exe。

支持两种模式：
- 双击：GUI 向导（欢迎 → 选目录/选项 → 进度 → 完成）；
- 命令行：`--silent --dir D:\\Forgehand`（自动化/自测用），
  `--uninstall --silent` 走卸载。
"""
from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

try:                                   # 让 Tk 用真实像素，避免 125%/150% 缩放下窗口超出屏幕
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass
from tkinter import filedialog, messagebox, ttk

APP_NAME = "锻匠"
APP_ID = "Forgehand"
VERSION = "2.4.3"
PUBLISHER = "Forgehand"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOG_PATH = Path(os.environ.get("TEMP", ".")) / "forgehand-install.log"


def log(message: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(f"[{time.strftime('%H:%M:%S')}] {message}\n")
    except OSError:
        pass


def resource_dir() -> Path:
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else Path(__file__).resolve().parent


PAYLOAD_OVERRIDE: Path | None = None


def payload() -> Path:
    if PAYLOAD_OVERRIDE is not None:
        return PAYLOAD_OVERRIDE
    return resource_dir() / "payload"


def default_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "Programs" / APP_ID


def powershell(script: str) -> None:
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                   check=False, creationflags=CREATE_NO_WINDOW,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ps_quote(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def desktop_dir() -> Path:
    script = "[Environment]::GetFolderPath('Desktop')"
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                             capture_output=True, text=True, timeout=20,
                             creationflags=CREATE_NO_WINDOW)
        path = Path(out.stdout.strip())
        if path.is_dir():
            return path
    except (OSError, subprocess.SubprocessError):
        pass
    return Path.home() / "Desktop"


def start_menu_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def make_shortcut(link: Path, target: Path, workdir: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "$ws=New-Object -ComObject WScript.Shell;"
        f"$s=$ws.CreateShortcut({ps_quote(link)});"
        f"$s.TargetPath={ps_quote(target)};"
        f"$s.WorkingDirectory={ps_quote(workdir)};"
        f"$s.IconLocation={ps_quote(str(target) + ',0')};"
        f"$s.Description={ps_quote(APP_NAME + ' Agent Forge')};"
        "$s.Save()")
    powershell(script)


def remove_shortcuts() -> None:
    for link in (desktop_dir() / f"{APP_NAME}.lnk",
                 start_menu_dir() / APP_NAME / f"{APP_NAME}.lnk"):
        try:
            link.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        (start_menu_dir() / APP_NAME).rmdir()
    except OSError:
        pass


def write_registry(target: Path) -> None:
    import winreg

    key_path = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
        values = {
            "DisplayName": f"{APP_NAME}（Agent Forge）",
            "DisplayVersion": VERSION,
            "Publisher": PUBLISHER,
            "DisplayIcon": str(target / f"{APP_ID}.exe"),
            "InstallLocation": str(target),
            "UninstallString": f'cmd /c ""{target / "uninstall.cmd"}""',
            "QuietUninstallString": f'cmd /c ""{target / "uninstall.cmd"}""',
            "NoModify": 1,
            "NoRepair": 1,
        }
        for name, value in values.items():
            kind = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
            winreg.SetValueEx(key, name, 0, kind, value)


def remove_registry() -> None:
    import winreg

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER,
                         rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}")
    except OSError:
        pass


def kill_app() -> None:
    """升级/卸载前先结束正在运行的实例；onefile 会留一个子进程，必须按名字杀。"""
    subprocess.run(["taskkill", "/f", "/im", f"{APP_ID}.exe"],
                   check=False, creationflags=CREATE_NO_WINDOW,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def install(target: Path, desktop: bool = True, startmenu: bool = True,
            progress=lambda p, m: None, register: bool = True) -> None:
    kill_app()
    src = payload()
    exe_src = src / f"{APP_ID}.exe"
    if not exe_src.is_file():
        raise RuntimeError("安装包损坏：找不到主程序")
    target.mkdir(parents=True, exist_ok=True)
    marker = target / ".forgehand-install"
    if (not marker.exists() and any(target.iterdir())):
        raise RuntimeError("目标目录不是空目录，也不是锻匠安装目录；请选择空文件夹，避免卸载误删用户文件")
    marker.write_text(f"{APP_NAME} {VERSION}\n", encoding="utf-8")
    progress(10, "复制主程序…")
    shutil.copy2(exe_src, target / f"{APP_ID}.exe")
    for name in ("README.txt", "使用说明.txt"):
        doc = src / name
        if doc.is_file():
            shutil.copy2(doc, target / "使用说明.txt")
            break
    (target / "version.txt").write_text(
        f"{APP_NAME} {VERSION}\n安装目录: {target}\n", encoding="utf-8")
    progress(45, "写入卸载脚本…")
    write_uninstall_script(target)
    if desktop:
        progress(65, "创建桌面快捷方式…")
        make_shortcut(desktop_dir() / f"{APP_NAME}.lnk",
                      target / f"{APP_ID}.exe", target)
    if startmenu:
        progress(78, "创建开始菜单项…")
        make_shortcut(start_menu_dir() / APP_NAME / f"{APP_NAME}.lnk",
                      target / f"{APP_ID}.exe", target)
    if register:
        progress(90, "登记卸载信息…")
        write_registry(target)
    progress(100, "安装完成")


def write_uninstall_script(target: Path) -> None:
    """轻量卸载脚本：不复制 60MB 安装包，设置里的卸载项直接调它。"""
    script = rf"""@echo off
setlocal
taskkill /f /im {APP_ID}.exe >nul 2>&1
reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{APP_ID}" /f >nul 2>&1
del "%USERPROFILE%\\Desktop\\{APP_NAME}.lnk" >nul 2>&1
del "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\{APP_NAME}\\{APP_NAME}.lnk" >nul 2>&1
rmdir "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\{APP_NAME}" >nul 2>&1
cd /d "%TEMP%"
rmdir /s /q "{target}\.harness" 2>nul
rmdir /s /q "{target}\.agent_logs" 2>nul
rmdir /s /q "{target}\.agent_cache" 2>nul
rmdir /s /q "{target}\.worktrees" 2>nul
del /q "{target}\.forgehand-install" 2>nul
rmdir "{target}" 2>nul
"""
    (target / "uninstall.cmd").write_text(script, encoding="gbk", errors="replace")


def uninstall(target: Path, register: bool = True) -> None:
    kill_app()
    remove_shortcuts()
    if register:
        remove_registry()
    log(f"uninstall {target}")
    for name in (f"{APP_ID}.exe", "使用说明.txt", "README.txt", "version.txt",
                 "uninstall.cmd", "config.json"):
        try:
            (target / name).unlink(missing_ok=True)
        except OSError:
            pass
    for name in (".harness", ".agent_logs", ".agent_cache", ".worktrees",
                 ".forgehand-install"):
        try:
            shutil.rmtree(target / name)
        except OSError:
            pass
    try:
        target.rmdir()          # 只有空了才成功；用户文件原样保留
    except OSError:
        pass


class Wizard(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} 安装向导")
        # 固定左上角 + 固定尺寸：多屏 / 高 DPI 下用 winfo_screenwidth 居中
        # 会算到虚拟桌面坐标，窗口容易跑到屏幕外。
        self.geometry("820x600+40+40")
        self.minsize(680, 500)
        self.configure(bg="#0f172a")
        self.resizable(True, True)
        try:
            self.iconbitmap(str(resource_dir() / "icon" / "forgehand.ico"))
        except tk.TclError:
            pass
        self.target = tk.StringVar(value=str(default_dir()))
        self.opt_desktop = tk.BooleanVar(value=True)
        self.opt_startmenu = tk.BooleanVar(value=True)
        self.opt_launch = tk.BooleanVar(value=True)
        self.page = 0
        self.queue: queue.Queue = queue.Queue()
        self._build_style()
        self._build()
        self._show_page(0)
        self._poll()

    def _build_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background="#0f172a")
        style.configure("Card.TFrame", background="#111c33")
        style.configure("TLabel", background="#0f172a", foreground="#e5e7eb",
                        font=("Microsoft YaHei UI", 10))
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 18, "bold"),
                        foreground="#5eead4")
        style.configure("Sub.TLabel", foreground="#93a4b8",
                        font=("Microsoft YaHei UI", 9))
        style.configure("Step.TLabel", foreground="#64748b",
                        font=("Microsoft YaHei UI", 9))
        style.configure("TCheckbutton", background="#0f172a", foreground="#e5e7eb",
                        font=("Microsoft YaHei UI", 10))
        style.configure("TEntry", fieldbackground="#0b1220", foreground="#e5e7eb")
        style.configure("Accent.TButton", background="#0d9488", foreground="#ffffff",
                        font=("Microsoft YaHei UI", 10, "bold"), padding=(14, 8))
        style.map("Accent.TButton", background=[("active", "#14b8a6")])
        style.configure("TButton", font=("Microsoft YaHei UI", 9), padding=(10, 6))
        style.configure("Horizontal.TProgressbar", background="#5eead4",
                        troughcolor="#1e293b", borderwidth=0)

    def _build(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", padx=28, pady=(24, 6))
        ttk.Label(header, text=f"{APP_NAME} 安装向导", style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text=f"Agent Forge · 版本 {VERSION} · 本地优先 · 自带 API Key",
                  style="Sub.TLabel").pack(anchor="w", pady=(4, 0))

        # 底部按钮先占位（side=bottom），再让正文 expand ——
        # 反过来 pack 会把按钮挤出窗口（高 DPI 下尤其明显）。
        footer = ttk.Frame(self)
        footer.pack(side="bottom", fill="x", padx=28, pady=(0, 16))
        self.step = ttk.Label(footer, text="", style="Step.TLabel")
        self.step.pack(side="left")
        # 右起：下一步 → 上一步 → 取消（pack(right) 先放的靠最右）
        self.next_btn = ttk.Button(footer, text="下一步", style="Accent.TButton",
                                   command=self._next)
        self.next_btn.pack(side="right", padx=(8, 0))
        self.back_btn = ttk.Button(footer, text="上一步", command=self._back)
        self.back_btn.pack(side="right", padx=(8, 0))
        self.cancel_btn = ttk.Button(footer, text="取消", command=self.destroy)
        self.cancel_btn.pack(side="right")

        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True, padx=28, pady=10)
        self._page_welcome()
        self._page_options()
        self._page_progress()
        self._page_done()

    # ---------- 页面 ----------
    def _page_welcome(self) -> None:
        frame = ttk.Frame(self.body)
        self.pages = [frame]
        box = tk.Frame(frame, bg="#111c33", highlightthickness=1,
                       highlightbackground="#1e3a5f")
        box.pack(fill="both", expand=True)
        text = (
            f"这个向导会把 {APP_NAME} 安装到你的电脑，并创建桌面 / 开始菜单快捷方式。\n\n"
            "安装过程不需要管理员权限，也不会修改系统目录。\n"
            "安装包是单个 exe，安装完成后可以直接把安装目录拷到 U 盘带走。\n\n"
            "第一次启动会显示使用说明：选项目 → 填 API Key → 新建任务。\n"
            "API Key 只保存在本机（钥匙串优先，失败才降级本地文件），作者不会收到。")
        tk.Label(box, text=text, justify="left", anchor="nw", bg="#111c33",
                 fg="#dbe6f1", font=("Microsoft YaHei UI", 10),
                 wraplength=720).pack(fill="both", expand=True, padx=22, pady=22)

    def _page_options(self) -> None:
        frame = ttk.Frame(self.body)
        self.pages.append(frame)
        ttk.Label(frame, text="安装位置").pack(anchor="w")
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(6, 14))
        ttk.Entry(row, textvariable=self.target).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="浏览…", command=self._browse).pack(side="left", padx=(8, 0))
        ttk.Label(frame, text="默认装到当前用户目录，不需要管理员；也可以装到 D 盘。",
                  style="Sub.TLabel").pack(anchor="w")
        ttk.Label(frame, text="选项").pack(anchor="w", pady=(18, 4))
        ttk.Checkbutton(frame, text="创建桌面快捷方式", variable=self.opt_desktop).pack(anchor="w")
        ttk.Checkbutton(frame, text="创建开始菜单项", variable=self.opt_startmenu).pack(anchor="w")
        ttk.Checkbutton(frame, text="安装完成后立即启动", variable=self.opt_launch).pack(anchor="w")
        ttk.Label(frame,
                  text="卸载：Windows 设置 → 应用 → 锻匠 → 卸载，或运行安装目录里的 uninstall.cmd（会保留/删除数据见说明）。",
                  style="Sub.TLabel").pack(anchor="w", pady=(16, 0))

    def _page_progress(self) -> None:
        frame = ttk.Frame(self.body)
        self.pages.append(frame)
        self.progress_text = tk.StringVar(value="准备安装…")
        ttk.Label(frame, textvariable=self.progress_text, style="TLabel").pack(anchor="w")
        self.bar = ttk.Progressbar(frame, mode="determinate", maximum=100)
        self.bar.pack(fill="x", pady=(10, 8))
        self.detail = tk.StringVar(value="")
        ttk.Label(frame, textvariable=self.detail, style="Sub.TLabel").pack(anchor="w")

    def _page_done(self) -> None:
        frame = ttk.Frame(self.body)
        self.pages.append(frame)
        self.done_text = tk.StringVar()
        tk.Label(frame, textvariable=self.done_text, justify="left", anchor="nw",
                 bg="#0f172a", fg="#dbe6f1", font=("Microsoft YaHei UI", 10),
                 wraplength=720).pack(fill="x", pady=(4, 14))
        row = ttk.Frame(frame)
        row.pack(anchor="w")
        ttk.Button(row, text="打开安装目录", command=self._open_dir).pack(side="left")
        ttk.Button(row, text="立即启动", style="Accent.TButton",
                   command=self._launch_now).pack(side="left", padx=10)

    # ---------- 控制 ----------
    def _show_page(self, index: int) -> None:
        self.page = index
        for i, frame in enumerate(self.pages):
            frame.pack_forget()
            if i == index:
                frame.pack(fill="both", expand=True)
        label = {0: "第 1 步 / 共 3 步：欢迎", 1: "第 2 步 / 共 3 步：安装位置与选项",
                 2: "第 3 步 / 共 3 步：安装", 3: "完成"}[index]
        self.step.config(text=label)
        self.back_btn.config(state="normal" if index == 1 else "disabled")
        self.next_btn.config(text={0: "下一步", 1: "安装", 2: "安装中…", 3: "完成"}[index],
                             state="disabled" if index == 2 else "normal")
        self.cancel_btn.config(state="normal" if index < 2 else "disabled")

    def _back(self) -> None:
        if self.page == 1:
            self._show_page(0)

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(title="选择安装目录",
                                         initialdir=str(default_dir()))
        if chosen:
            self.target.set(chosen)

    def _next(self) -> None:
        if self.page == 0:
            self._show_page(1)
            return
        if self.page == 1:
            target = Path(self.target.get().strip() or default_dir())
            if not target.is_absolute():
                messagebox.showerror("路径不对", "请选择绝对路径")
                return
            try:
                target.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                messagebox.showerror("无法创建目录", str(exc))
                return
            self._show_page(2)
            threading.Thread(target=self._run_install, args=(target,),
                             daemon=True).start()
            return
        if self.page == 3:
            self.destroy()

    def _run_install(self, target: Path) -> None:
        try:
            install(target, self.opt_desktop.get(), self.opt_startmenu.get(),
                    progress=lambda p, m: self.queue.put(("progress", p, m)))
            self.queue.put(("done", target))
        except Exception as exc:      # noqa: BLE001 —— 安装失败必须让用户看到
            log(f"install failed: {exc}")
            self.queue.put(("error", str(exc)))

    def _poll(self) -> None:
        try:
            while True:
                item = self.queue.get_nowait()
                if item[0] == "progress":
                    self.bar["value"] = item[1]
                    self.progress_text.set(item[2])
                elif item[0] == "done":
                    self.target_dir = item[1]
                    self.done_text.set(
                        f"{APP_NAME} 已安装到：\n{self.target_dir}\n\n"
                        "桌面和开始菜单快捷方式已创建。\n"
                        "第一次启动会显示使用说明；API Key 在页面左侧填写。\n\n"
                        "以后要更新：重新运行新的安装包即可，配置和任务会保留。")
                    self._show_page(3)
                    self.bar["value"] = 100
                    if self.opt_launch.get():
                        self._launch_now()
                elif item[0] == "error":
                    messagebox.showerror("安装失败", item[1])
                    self._show_page(1)
        except queue.Empty:
            pass
        self.after(120, self._poll)

    def _open_dir(self) -> None:
        target = getattr(self, "target_dir", Path(self.target.get()))
        try:
            os.startfile(target)  # noqa: S606 —— 打开资源管理器
        except OSError:
            pass

    def _launch_now(self) -> None:
        target = getattr(self, "target_dir", Path(self.target.get()))
        exe = target / f"{APP_ID}.exe"
        if exe.is_file():
            subprocess.Popen([str(exe)], cwd=str(target),
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def main(argv: list[str]) -> int:
    global PAYLOAD_OVERRIDE
    args = argv[1:]
    silent = "--silent" in args
    uninstall_mode = "--uninstall" in args
    target = default_dir()
    for i, arg in enumerate(args):
        if arg == "--payload" and i + 1 < len(args):
            PAYLOAD_OVERRIDE = Path(args[i + 1])
        elif arg == "--dir" and i + 1 < len(args):
            target = Path(args[i + 1])
        elif arg.startswith("--dir="):
            target = Path(arg.split("=", 1)[1])
    if silent:
        try:
            if uninstall_mode:
                uninstall(target, register="--no-reg" not in args)
            else:
                install(target, "--desktop" in args, "--startmenu" in args,
                        progress=lambda p, m: log(f"{p}% {m}"),
                        register="--no-reg" not in args)
            return 0
        except Exception as exc:      # noqa: BLE001
            log(f"silent failed: {exc}")
            if sys.stderr:
                print(f"ERROR: {exc}", file=sys.stderr)
            return 1
    if uninstall_mode:
        uninstall(target, register="--no-reg" not in args)
        return 0
    Wizard().mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
