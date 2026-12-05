"""R45：关闭窗口最小化到托盘。"""
from src.core import tray


class _Window:
    def __init__(self):
        self.hidden = False
        self.destroyed = False

    def hide(self):
        self.hidden = True

    def destroy(self):
        self.destroyed = True


def test_close_hides_window_and_cancels_close():
    window = _Window()
    closer = tray.CloseToTray(window)
    assert closer.closing() is False
    assert window.hidden is True


def test_tray_quit_really_closes():
    window = _Window()
    closer = tray.CloseToTray(window)
    closer.quit()
    assert window.destroyed is True
    assert closer.closing() is True


def test_tray_module_imports_without_windows():
    assert hasattr(tray, "Tray")
    assert hasattr(tray, "CloseToTray")
