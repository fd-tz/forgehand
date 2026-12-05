# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包规格：Forgehand（锻匠）。

关键约定：
1. **代码从 src/ 打进包里，配置和 .harness 留在 exe 同级目录** ——
   `src/core/runtime.py` 负责把"可写根"和"只读资源根"分开；
   否则 onefile 每次启动换临时目录，用户的 config.json 会凭空消失。
2. **不打包 pytest / ruff**：验收要跑的是用户项目自己的环境，
   打包版通过 `runtime.python_executable()` 找本机 Python。
3. **WebView2 不进包**：它是 Windows 系统组件；pywebview 只在装了的时候
   才收集，没装也能打包（运行时会降级到 app / browser 档并明确提示）。
"""
import os

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent          # packaging/ 的上一级 = 项目根

# 窗口子系统：双击不弹终端；从 cmd 启动时 runtime.attach_console()
# 把 stdout/stderr 接回父控制台，CLI 输出不丢。
CONSOLE = False

datas = [
    (str(ROOT / "src" / "prompts"), "src/prompts"),
    (str(ROOT / "src" / "ui" / "assets"), "src/ui/assets"),
    (str(ROOT / "src" / "ui" / "vendor"), "src/ui/vendor"),
    (str(ROOT / "src" / "ui" / "samples"), "src/ui/samples"),
    (str(ROOT / "src" / "ui" / "plugins"), "src/ui/plugins"),
    (str(ROOT / "config.example.json"), "."),
]

ICON = ROOT / "packaging" / "forgehand.ico"

hiddenimports = []
hook_dirs = []
try:                                            # keyring 的 Windows 后端是按名字加载的
    hiddenimports += collect_submodules("keyring.backends")
except Exception:
    pass
try:                                            # 装了 pywebview 才收集 WebView2 后端
    import webview  # noqa: F401
    hiddenimports += ["webview.platforms.edgechromium",
                      "webview.platforms.winforms"]
except Exception:
    pass
try:
    # pythonnet 自带一个 PyInstaller hook（hook-clr.py），负责把
    # Python.Runtime.dll 收进包里。不把它的目录加进 hookspath，打出来的
    # exe 会在 webview.start() 时炸：
    #   Failed to resolve Python.Runtime.Loader.Initialize …
    import pythonnet

    hook_dirs.append(str(Path(pythonnet.__file__).parent / "_pyinstaller"))
    hiddenimports += ["clr_loader", "clr_loader.netfx", "clr_loader.ffi",
                      "clr_loader.ffi.netfx"]
except Exception:
    pass

a = Analysis(
    [str(ROOT / "packaging" / "forgehand_entry.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=hook_dirs,
    runtime_hooks=[],
    excludes=[
        "pytest", "ruff", "pypdf", "tkinter.test",
        # WebView2 是唯一要用的 GUI 后端；把 Qt/GTK 系排除掉，
        # 否则包里会多出几百 MB 的 Qt DLL（pywebview 只是"可选依赖"）。
        "PyQt5", "PyQt6", "PySide2", "PySide6", "gi",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Forgehand",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=CONSOLE,       # 窗口子系统：双击不弹终端，CLI 由 runtime 接管父控制台
    disable_windowed_traceback=False,
    icon=str(ICON) if ICON.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Forgehand",
)
