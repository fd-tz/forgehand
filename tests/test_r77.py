"""R77：通用多轮对话带历史。"""
from types import SimpleNamespace

from src.harness import chat_api


def test_general_chat_uses_history(monkeypatch, tmp_path):
    captured = {}

    class _Result:
        content = "好的"

    def fake_chat(**kw):
        captured["messages"] = kw["messages"]
        return _Result()

    monkeypatch.setattr(chat_api.llm, "chat", fake_chat)
    server = SimpleNamespace(config={"model": {"model": "m", "base_url": "u"}},
                             store=None)
    data = chat_api.reply(server, "", "继续", history=[
        {"role": "user", "content": "你好"},
        {"role": "assistant", "content": "你好，我是锻匠"},
    ])
    assert data["reply"] == "好的"
    roles = [m["role"] for m in captured["messages"]]
    assert roles[0] == "system"
    assert roles[-3:] == ["user", "assistant", "user"]
    assert captured["messages"][-1]["content"] == "继续"


def test_page_has_general_chat_entry():
    from src.harness.webui_page import PAGE
    assert "function newChat" in PAGE and "chatThread" in PAGE
