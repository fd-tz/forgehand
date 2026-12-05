"""R59：DSH 式侧栏 + 任务对话 / 完成说明。"""
from src.core import config as cfgmod
from src.harness import chat_api
from src.harness.tasks import Task
from src.harness.webui import UIServer


def test_completion_summary_has_files(tmp_path):
    project = tmp_path / "proj"
    (project / "docs").mkdir(parents=True)
    (project / "docs" / "article.md").write_text("# 文\n", encoding="utf-8")
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    task = Task("T-1", "写文章", profile="writing", status="done",
                note="已完成，文件在 docs/")
    server.store.add(task)
    data = chat_api.summary(server, "T-1")
    assert data["status"] == "done"
    assert "docs/article.md" in data["markdown"]
    assert "看作品" in data["markdown"]


def test_page_has_chat_and_dsh_sidebar():
    from src.harness.webui_page import PAGE

    for anchor in ("chatBody", "chatInput", "sendChat", "/api/task-summary",
                   "sideTop", "sideNav", "syncChatTask", "paneChat", "fullChatMsgs", "fullChatInput", "quickChat", "openChat"):
        assert anchor in PAGE, anchor
