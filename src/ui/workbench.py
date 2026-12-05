"""工作台启动：本地服务 + 独立窗口。

从 main.py 拆出来：这段要处理"窗口打不开怎么办"的三层降级与保活循环，
留在 CLI 分发里会让 main.py 超过 800 行上限，也让窗口形态的细节混进参数解析。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core import desktop, runtime
from ..harness.webui import UIServer
from . import terminal as ui


def run_workbench(root: Path, cfg: dict[str, Any], port: int = 8787,
                  project: str | None = None, window: str = "") -> int:
    """工作台入口：任何异常都转成"看得见的提示 + diagnose.txt"。

    双击启动时没有控制台，异常如果只打到 stderr 就等于没发生 ——
    用户只看到"没反应"。这里兜底写诊断报告并弹框。
    """
    try:
        return _run_workbench(root, cfg, port=port, project=project, window=window)
    except Exception as exc:      # noqa: BLE001 —— 启动兜底，必须接住所有异常
        from ..core import selfcheck

        path = selfcheck.write()
        message = f"{type(exc).__name__}: {exc}"
        ui.fail(f"工作台启动失败：{message}")
        ui.warn(f"诊断报告: {path}")
        if runtime.is_frozen() and not runtime.has_console():
            desktop.message_box(
                f"锻匠启动失败：{message}\n\n诊断报告已写入：\n{path}\n"
                f"请把它发给作者，或在命令行运行 --diagnose 查看。")
        return 1


def _run_workbench(root: Path, cfg: dict[str, Any], port: int = 8787,
                   project: str | None = None, window: str = "") -> int:
    """启动本地工作台，并在独立窗口里打开它（不依赖浏览器）。

    窗口形态来自 config.ui.window（auto / webview / app / browser）：
    WebView2 优先，`--app` 其次，最后才是浏览器。实际用了哪一档会打印出来，
    不静默降级 —— 用户得知道自己的窗口是不是真独立窗口。
    """
    if project:
        raw = Path(project)
    else:
        from ..harness import workspace
        raw = workspace.initial_project(root) or Path(cfg.get("workspace") or ".")
    if not raw.is_absolute():
        raw = Path(root) / raw          # 相对 workspace 按应用根解析，不按 cwd
    target = raw.expanduser().resolve()
    if not target.is_dir() and not project:
        target = Path(root)
    if not target.is_dir():
        ui.fail(f"项目目录不存在: {target}")
        return 1
    server = UIServer(root, cfg, project=target, port=port)
    try:
        url = server.start()
    except OSError as exc:
        ui.fail(f"Web 工作台启动失败: {exc}")
        if runtime.is_frozen() and not runtime.has_console():
            desktop.message_box(f"工作台启动失败：{exc}\n（端口 {port} 可能被占用）")
        return 1
    ui.ok(f"Web 工作台: {url}")
    ui_cfg = cfg.get("ui") or {}
    mode = window or str(ui_cfg.get("window", "auto"))
    bridge = runtime.prepare_clr_bridge()
    if bridge:
        ui.ok(f"窗口桥接: {bridge}")
    else:
        reason = runtime.bridge_status()
        if reason and reason != "ok":
            ui.warn(f"窗口桥接未启用: {reason}")
    try:
        if mode in ("app", "browser"):
            runtime.close_splash()
        used = desktop.open_window(
            url, "Forgehand", mode=mode,
            width=int(ui_cfg.get("width", 1440)),
            height=int(ui_cfg.get("height", 900)),
            on_start=runtime.close_splash)
    except desktop.WindowError as exc:
        runtime.close_splash()
        ui.warn(f"独立窗口打不开: {exc}")
        server.stop()
        if runtime.is_frozen() and not runtime.has_console():
            # 窗口版没有控制台，错误只能弹框；顺带把地址给出去。
            desktop.message_box(f"独立窗口打不开：{exc}\n\n可手动访问 {url}")
            return 1
        ui.ok(f"请手动访问 {url}；Ctrl+C 停止")
        used = "browser"
    if used == "browser":
        ui.warn("当前是浏览器窗口（依赖浏览器）。"
                "安装 pywebview 后可用 WebView2 独立窗口：pip install pywebview")
        desktop.keep_alive()
    else:
        ui.ok(f"窗口已关闭（{used}）")
    server.stop()
    return 0
