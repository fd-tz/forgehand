"""桌面提醒文案：原因和下一步必须一起出现。"""
import time

from src.harness import desktop_notify
from src.harness.desktop_notify import format_confirm_message, format_task_message


def test_task_message_contains_reason_and_action():
    text = format_task_message("T-1", "写代码", "group_limit",
                               "硬止损：直接点续跑即可。", "token 208021")
    assert "T-1" in text
    assert "group_limit" in text
    assert "直接点续跑" in text
    assert "208021" in text


def test_confirm_message_explains_ok_and_cancel():
    text = format_confirm_message("T-1", "写代码", "group_limit",
                                  "硬止损：直接点续跑即可。")
    assert "【确定】立即续跑" in text
    assert "【取消】结束" in text


def test_confirm_ok_calls_resume(monkeypatch):
    monkeypatch.setattr(desktop_notify, "confirm", lambda *a: True)
    called = []
    desktop_notify.confirm_task("T-1", "写代码", "group_limit", "续跑",
                                lambda: called.append("resume"))
    for _ in range(50):
        if called:
            break
        time.sleep(0.01)
    assert called == ["resume"]
