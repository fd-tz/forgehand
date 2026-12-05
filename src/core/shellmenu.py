"""Windows 右键「用锻匠打开」：只写 HKCU，不需要管理员。

注册到常见代码扩展名；命令行是 `<exe> --open "%1"`。
"""
from __future__ import annotations

import os
import sys

EXTENSIONS = (".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css",
              ".json", ".md", ".txt", ".java", ".go", ".rs", ".c", ".cpp")
ROOT_KEY = r"Software\Classes\SystemFileAssociations"


def _exe() -> str:
    if getattr(sys, "frozen", False):
        return sys.executable
    return ""


def _base(ext: str) -> str:
    return rf"{ROOT_KEY}\{ext}\shell\Forgehand"


def _notify() -> None:
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass


def register() -> dict:
    if os.name != "nt":
        raise ValueError("右键菜单只支持 Windows")
    exe = _exe()
    if not exe:
        raise ValueError("源码运行时无法注册（需要打包后的 exe）")
    import winreg

    progid = r"Software\Classes\Forgehand.File"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, progid + r"\shell\open\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{exe}" --open "%1"')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, progid + r"\DefaultIcon") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, exe)
    app = r"Software\Classes\Applications\Forgehand.exe"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, app) as key:
        winreg.SetValueEx(key, "FriendlyAppName", 0, winreg.REG_SZ, "锻匠")
        winreg.SetValueEx(key, "ApplicationCompany", 0, winreg.REG_SZ, "Forgehand")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, app + r"\shell\open\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{exe}" --open "%1"')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, app + r"\DefaultIcon") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, exe)
    for ext in EXTENSIONS:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, app + r"\SupportedTypes") as key:
            winreg.SetValueEx(key, ext, 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              rf"Software\Classes\{ext}\OpenWithProgids") as key:
            winreg.SetValueEx(key, "Forgehand.File", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              rf"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{ext}\OpenWithList") as key:
            winreg.SetValueEx(key, "a", 0, winreg.REG_SZ, "Forgehand.exe")
            winreg.SetValueEx(key, "MRUList", 0, winreg.REG_SZ, "a")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _base(ext)) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "用锻匠打开")
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, exe)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _base(ext) + r"\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{exe}" --open "%1"')
    for base in (r"Software\Classes\*\shell\Forgehand",
                 r"Software\Classes\Directory\shell\Forgehand"):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "用锻匠打开")
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, exe)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f'"{exe}" --open "%1"')
    _notify()
    return {"ok": True, "count": len(EXTENSIONS)}


def unregister() -> dict:
    if os.name != "nt":
        raise ValueError("右键菜单只支持 Windows")
    import winreg

    removed = 0
    for ext in EXTENSIONS:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _base(ext) + r"\command")
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _base(ext))
            removed += 1
        except OSError:
            pass
    return {"ok": True, "removed": removed}


def status() -> dict:
    if os.name != "nt":
        return {"supported": False, "registered": False}
    import winreg

    registered = 0
    for ext in EXTENSIONS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _base(ext)):
                registered += 1
        except OSError:
            pass
    return {"supported": True, "registered": registered,
            "total": len(EXTENSIONS), "exe": _exe()}


def action(name: str) -> dict:
    if name == "register":
        return register()
    if name == "unregister":
        return unregister()
    return status()
