"""R62：右键「用锻匠打开」+ 初始项目不再沙箱。"""
from src.core import shellmenu


def test_shell_menu_status_shape():
    data = shellmenu.status()
    assert "supported" in data and "registered" in data


def test_shell_menu_action_dispatch():
    assert shellmenu.action("status")["supported"] is True


def test_page_has_shell_menu_entry():
    from src.harness.webui_page import PAGE
    assert "shellMenu('register')" in PAGE
    assert "/api/shell-menu" in PAGE
