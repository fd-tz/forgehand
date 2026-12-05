"""关闭窗口 → 最小化到系统托盘（Windows，纯 ctypes，无第三方依赖）。

只在独立窗口（webview）档启用：点关闭时隐藏窗口、保留进程与服务；
托盘图标双击/菜单可恢复，菜单「退出」才真正结束进程。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import sys
import threading
from pathlib import Path

WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_COMMAND = 0x0111
WM_DESTROY = 0x0002
WM_QUIT = 0x0012
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
NIM_ADD, NIM_DELETE = 0, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 0x1, 0x2, 0x4
IDI_APPLICATION = 32512
IMAGE_ICON = 1
LR_LOADFROMFILE, LR_DEFAULTSIZE = 0x10, 0x40
MF_STRING = 0x0
TPM_RIGHTBUTTON, TPM_RETURNCMD = 0x2, 0x100
ID_SHOW, ID_QUIT = 1, 2


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", ctypes.c_uint), ("lpfnWndProc", ctypes.c_void_p),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", ctypes.c_void_p), ("hIcon", ctypes.c_void_p),
                ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p),
                ("lpszMenuName", ctypes.c_wchar_p),
                ("lpszClassName", ctypes.c_wchar_p)]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("hWnd", ctypes.c_void_p),
                ("uID", ctypes.c_uint), ("uFlags", ctypes.c_uint),
                ("uCallbackMessage", ctypes.c_uint),
                ("hIcon", ctypes.c_void_p), ("szTip", ctypes.c_wchar * 128),
                ("dwState", ctypes.c_uint), ("dwStateMask", ctypes.c_uint),
                ("szInfo", ctypes.c_wchar * 256), ("uVersion", ctypes.c_uint),
                ("szInfoTitle", ctypes.c_wchar * 64),
                ("dwInfoFlags", ctypes.c_uint), ("guidItem", ctypes.c_byte * 16),
                ("hBalloonIcon", ctypes.c_void_p)]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class CloseToTray:
    """可测试的关闭拦截：close 时隐藏；托盘“退出”时才允许真正关闭。"""

    def __init__(self, window) -> None:
        self.window = window
        self.quitting = False

    def closing(self) -> bool:
        if self.quitting:
            return True
        try:
            self.window.hide()
        except Exception:
            return True
        return False

    def quit(self) -> None:
        self.quitting = True
        try:
            self.window.destroy()
        except Exception:
            pass


def _icon_handle():
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.LoadIconW.restype = ctypes.c_void_p
    path = Path(getattr(sys, "_MEIPASS", "")) / "packaging" / "forgehand.ico"
    if path.is_file():
        handle = user32.LoadImageW(None, str(path), IMAGE_ICON, 0, 0,
                                   LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if handle:
            return handle
    return user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))


class Tray:
    def __init__(self, title: str, on_show, on_quit) -> None:
        self.title = title
        self.on_show = on_show
        self.on_quit = on_quit
        self._thread: threading.Thread | None = None
        self._hwnd: int | None = None
        self._nid = None

    def start(self) -> None:
        if os.name != "nt":
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
      try:
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32
        user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
        user32.CreateWindowExW.argtypes = [
            ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        user32.CreateWindowExW.restype = ctypes.c_void_p
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG),
                                       ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
        user32.GetMessageW.restype = ctypes.c_int
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.AppendMenuW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                       ctypes.c_size_t, ctypes.c_wchar_p]
        shell32.Shell_NotifyIconW.argtypes = [ctypes.c_uint,
                                              ctypes.POINTER(_NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = ctypes.c_bool
        user32.DefWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                          ctypes.c_ulonglong, ctypes.c_longlong]
        user32.DefWindowProcW.restype = ctypes.c_longlong
        user32.DestroyWindow.argtypes = [ctypes.c_void_p]
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                        ctypes.c_ulonglong, ctypes.c_longlong]
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        user32.CreatePopupMenu.restype = ctypes.c_void_p
        user32.DestroyMenu.argtypes = [ctypes.c_void_p]
        user32.TrackPopupMenu.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                          ctypes.c_int, ctypes.c_int,
                                          ctypes.c_int, ctypes.c_void_p,
                                          ctypes.c_void_p]
        user32.TrackPopupMenu.restype = ctypes.c_int
        user32.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_longlong, ctypes.c_void_p,
                                     ctypes.c_uint, ctypes.c_ulonglong,
                                     ctypes.c_longlong)
        self._wndproc = WNDPROC(self._proc)
        wc = _WNDCLASSW()
        wc.lpfnWndProc = ctypes.cast(self._wndproc, ctypes.c_void_p)
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.lpszClassName = "ForgehandTrayWindow"
        user32.RegisterClassW(ctypes.byref(wc))
        hwnd = user32.CreateWindowExW(0, "ForgehandTrayWindow", "", 0,
                                      0, 0, 0, 0, None, None,
                                      wc.hInstance, None)
        if not hwnd:
            return
        self._hwnd = hwnd
        nid = _NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = _icon_handle()
        nid.szTip = self.title[:127]
        self._nid = nid
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        user32.DestroyWindow(hwnd)
      except Exception as exc:
        try:
            Path(os.environ.get("TEMP", "."), "forgehand_tray.log").write_text(
                repr(exc), encoding="utf-8")
        except OSError:
            pass

    def _proc(self, hwnd, msg, wparam, lparam):  # noqa: ANN001
        user32 = ctypes.windll.user32
        if msg == WM_COMMAND:
            cmd = int(wparam) & 0xFFFF
            if cmd == ID_SHOW:
                self.on_show()
            elif cmd == ID_QUIT:
                self.on_quit()
            return 0
        if msg == WM_TRAY:
            if lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                self.on_show()
            elif lparam == WM_RBUTTONUP:
                menu = user32.CreatePopupMenu()
                user32.AppendMenuW(menu, MF_STRING, ID_SHOW, "显示锻匠")
                user32.AppendMenuW(menu, MF_STRING, ID_QUIT, "退出")
                pt = _POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                user32.SetForegroundWindow(hwnd)
                cmd = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD,
                                            pt.x, pt.y, 0, hwnd, None)
                user32.DestroyMenu(menu)
                if cmd == ID_SHOW:
                    self.on_show()
                elif cmd == ID_QUIT:
                    self.on_quit()
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def stop(self) -> None:
        if self._hwnd:
            ctypes.windll.user32.PostMessageW(self._hwnd, WM_DESTROY, 0, 0)
