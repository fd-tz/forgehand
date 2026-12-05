"""R78：通用对话持久化会话。"""
from src.harness import chat_store


def test_chat_session_roundtrip(tmp_path):
    data = chat_store.create(tmp_path, "新对话")
    chat_store.append(tmp_path, data["id"], "user", "你好")
    chat_store.append(tmp_path, data["id"], "assistant", "你好，我是锻匠")
    got = chat_store.load(tmp_path, data["id"])
    assert len(got["messages"]) == 2
    assert got["messages"][1]["content"] == "你好，我是锻匠"
    assert got["title"] == "你好"
    rows = chat_store.listing(tmp_path)
    assert rows[0]["id"] == data["id"]


def test_page_has_chat_sessions():
    from src.harness.webui_page import PAGE
    for anchor in ("/api/chats", "openChatSession", "chatSessionId", "loadChats"):
        assert anchor in PAGE, anchor
