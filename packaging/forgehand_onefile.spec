# -*- mode: python ; coding: utf-8 -*-
"""Onefile 构建规格（带 splash 文字进度条）。

CLI 的 --splash 不支持 text_pos，无法显示进度文字；本规格显式创建
Splash(text_pos=...) 供 packaging/forgehand_entry.py 的 pyi_splash.update_text 使用。
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
CONSOLE = False

datas = [
    (str(ROOT / "src" / "prompts"), "src/prompts"),
    (str(ROOT / "src" / "ui" / "assets"), "src/ui/assets"),
    (str(ROOT / "src" / "ui" / "vendor"), "src/ui/vendor"),
    (str(ROOT / "src" / "ui" / "samples"), "src/ui/samples"),
    (str(ROOT / "src" / "ui" / "plugins"), "src/ui/plugins"),
    (str(ROOT / "config.example.json"), "."),
    (str(ROOT / "packaging" / "forgehand.ico"), "packaging"),
]

ICON = ROOT / "packaging" / "forgehand.ico"
hiddenimports = ["tkinter", "tkinter.ttk"]
hook_dirs = []
try:
    hiddenimports += collect_submodules("keyring.backends")
except Exception:
    pass
try:
    import webview  # noqa: F401

    hiddenimports += ["webview.platforms.edgechromium",
                      "webview.platforms.winforms"]
except Exception:
    pass
try:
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
        "PyQt5", "PyQt6", "PySide2", "PySide6", "gi",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

splash = Splash(
    str(ROOT / "packaging" / "splash.png"),
    binaries=a.binaries,
    datas=a.datas,
    text_pos=(16, 12),
    text_size=10,
    text_color="#5eead4",
    always_on_top=True,
)

exe = EXE(
    pyz,
    a.scripts,
    splash,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="Forgehand",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=CONSOLE,
    disable_windowed_traceback=False,
    icon=str(ICON) if ICON.is_file() else None,
)
