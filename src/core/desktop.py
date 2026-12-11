"""独立窗口：把本地工作台装进自己的窗口，**不启动浏览器**。

为什么不能再用「浏览器 --app」：
    `--app` 只是把浏览器换成无地址栏皮肤 —— 进程还是浏览器，
    用户机器上没装 Edge/Chrome 就打不开，打包成 exe 后更不该假设它在。
    真正"独立窗口"的落点是 **WebView2**：Windows 10/11 的系统组件
    （随 Edge 一起装，但不是浏览器应用），pywebview 在 Windows 上
    就是用它渲染。窗口有自己的标题栏、能缩放、能关闭，地址栏和书签都不存在。

三档，按优先级：
    webview  pywebview + WebView2 —— 首选，零浏览器依赖
    app      Edge/Chrome `--app`  —— 仅当 WebView2 缺失时兜底（仍依赖浏览器）
    browser  默认浏览器            —— 最后兜底，调用方要明确警告

选哪档由 config.ui.window 决定：auto / webview / app / browser。
auto 的顺序是 webview → app → browser，并且始终把实际用了哪档**返回**给调用方，
不静默降级 —— 用户得知道自己看到的窗口是不是真独立窗口。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

MODES = ("auto", "webview", "app", "browser")


class WindowError(RuntimeError):
    """窗口打不开（缺 WebView2 运行库 / 没有可用浏览器）。"""


def webview_available() -> bool:
    """pywebview 是否可导入（真正的独立窗口能力）。"""
    try:
        import webview  # noqa: F401
    except Exception:      # ImportError 之外，缺 DLL 也可能在这里炸
        return False
    return True


def edge_app_candidates() -> list[str]:
    """Edge / Chrome 可执行文件的候选路径（`--app` 兜底用）。"""
    candidates: list[str] = []
    for name in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        located = shutil.which(name)
        if located:
            candidates.append(located)
    for base in (os.environ.get("ProgramFiles(x86)"),
                 os.environ.get("ProgramFiles"),
                 os.environ.get("LOCALAPPDATA")):
        if not base:
            continue
        for name in ("Microsoft/Edge/Application/msedge.exe",
                     "Google/Chrome/Application/chrome.exe"):
            candidates.append(str(Path(base) / name))
    return [item for item in candidates if Path(item).is_file()]


def select_backend(mode: str = "auto") -> str:
    """按配置挑一档实现；挑不到就抛 WindowError。"""
    mode = (mode or "auto").strip().lower()
    if mode not in MODES:
        mode = "auto"
    if mode in ("auto", "webview") and webview_available():
        return "webview"
    if mode == "webview":
        raise WindowError(
            "config.ui.window=webview，但 pywebview / WebView2 不可用。"
            "请安装：pip install pywebview（Windows 自带的 WebView2 运行库）")
    if mode in ("auto", "app") and edge_app_candidates():
        return "app"
    if mode == "app":
        raise WindowError("config.ui.window=app，但没有找到 Edge / Chrome")
    if mode == "browser":
        return "browser"
    return "browser"        # auto 的最后兜底：调用方会提示"这依赖浏览器"


def open_window(url: str, title: str = "Forgehand", mode: str = "auto",
                width: int = 1440, height: int = 900,
                wait: bool = True, on_start=None) -> str:
    """打开独立窗口，返回实际使用的档位（webview / app / browser）。

    失败会**逐档降级**而不是直接抛错：装了 pywebview 但机器缺 WebView2
    运行库时，用户至少还能用 app 档打开。每一档失败原因都会累计在最后的
    错误里，方便判断"到底是没装运行库还是没装浏览器"。

    wait=True 时阻塞到窗口关闭（webview / app）；browser 档不阻塞，
    由调用方自己保持进程存活 —— 它的窗口生命周期不归我们管。
    """
    mode = (mode or "auto").strip().lower()
    if mode not in MODES:
        mode = "auto"
    # 必须在**任何** webview / pythonnet 导入之前做：pywebview 在 import 阶段
    # 就把 clr 绑死了，之后再换路径不会生效（实测：错误仍指向原目录）。
    from . import runtime

    runtime.prepare_clr_bridge()
    order = ["webview", "app", "browser"] if mode == "auto" else [mode]
    failures: list[str] = []
    for backend in order:
        if backend == "webview" and not webview_available():
            failures.append("webview: 未安装 pywebview")
            continue
        if backend == "app" and not edge_app_candidates():
            failures.append("app: 没有找到 Edge / Chrome")
            continue
        try:
            if backend == "webview":
                _open_webview(url, title, width, height, on_start=on_start)
                return backend
            if backend == "app":
                if on_start is not None:
                    on_start()
                _open_app_window(url, width, height, wait=wait)
                return backend
            if webbrowser.open(url):
                if on_start is not None:
                    on_start()
                return backend
            failures.append("browser: 系统没有可用浏览器")
        except Exception as exc:        # 窗口后端起不来也要能降级
            failures.append(f"{backend}: {exc}")
    raise WindowError("窗口打不开 —— " + "；".join(failures))


def _open_webview(url: str, title: str, width: int, height: int,
                  on_start=None) -> None:
    """pywebview：Windows 走 WebView2，窗口独立、无地址栏。"""
    import webview

    window = webview.create_window(title, url, width=width, height=height,
                                   min_size=(960, 640), text_select=True)
    # 关闭 → 托盘：点 X 只隐藏窗口，托盘菜单「退出」才真正结束。
    from . import tray

    closer = tray.CloseToTray(window)
    def quit_app() -> None:
        # pywebview 的 destroy 在托盘线程里可能永久阻塞，不能先调它；
        # 托盘「退出」直接结束进程，保证一次生效。
        try:
            icon.stop()
        except Exception:
            pass
        os._exit(0)

    icon = tray.Tray("锻匠 Forgehand",
                     on_show=lambda: (window.show(), window.restore()),
                     on_quit=quit_app)

    def on_closing() -> bool:
        if closer.closing():
            icon.stop()
            return True
        return False

    try:
        window.events.closing += on_closing
        icon.start()
    except Exception:
        icon = None
    # gui="edgechromium" 显式指定 WebView2，避免落到 MSHTML（老 IE 内核）。
    try:
        webview.start(func=on_start, gui="edgechromium", debug=False)
    except TypeError:
        # 老版本 pywebview 没有 gui 参数：仍然启动，只是不强制后端。
        webview.start(func=on_start, debug=False)
    finally:
        if icon is not None:
            icon.stop()
    del window


def _open_app_window(url: str, width: int, height: int, wait: bool = True) -> None:
    """兜底：用浏览器的 --app 模式开一个无地址栏窗口。

    带独立的 `--user-data-dir`：否则用户已经开着 Edge 时，新命令会被
    转交给既有实例、进程立刻退出，看起来就是"窗口闪一下没了"。
    """
    exe = edge_app_candidates()[0]
    profile = Path(os.environ.get("LOCALAPPDATA") or r"C:\Temp") / "forgehand-edge"
    args = [exe, f"--app={url}", f"--window-size={width},{height}",
            f"--user-data-dir={profile}", "--no-first-run",
            "--no-default-browser-check"]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    if not wait:
        return
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()


def open_secondary(url: str) -> str:
    """在次级窗口打开工作台：只走 app / browser，不碰主线程的 WebView2。

    HTTP 处理线程里调 pywebview 会撞主线程限制，所以这条路径只用
    Edge `--app`（独立 profile）或默认浏览器。
    """
    try:
        open_window(url, "Forgehand", mode="app", wait=False)
        return url
    except WindowError:
        pass
    import webbrowser

    if not webbrowser.open(url):
        raise ValueError(f"没有可用窗口；请手动访问 {url}")
    return url


def keep_alive(interval: float = 0.5) -> None:
    """browser 档的保活循环：窗口在浏览器里，进程不能先退。"""
    try:
        while True:
            time.sleep(interval)
    except KeyboardInterrupt:
        pass


def message_box(text: str, title: str = "Forgehand") -> bool:
    """无控制台时的最后提示手段（窗口版 exe 里 print 没人看得见）。"""
    if os.name != "nt":
        return False
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, str(text), str(title), 0x40)
        return True
    except Exception:
        return False


def describe(mode: str = "auto") -> dict[str, object]:
    """自检用：当前环境实际能拿到哪一档。"""
    try:
        backend = select_backend(mode)
    except WindowError as exc:
        backend = f"不可用（{exc}）"
    return {
        "configured": mode,
        "backend": backend,
        "webview": webview_available(),
        "edge": bool(edge_app_candidates()),
        "platform": sys.platform,
    }
