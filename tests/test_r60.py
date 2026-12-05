"""R60：标题/指令分离 + 跑完日志折叠 + 继续修改。"""
from src.core import config as cfgmod
from src.harness.webui import UIServer


def _server(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    return UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)


def test_title_and_instruction_are_separate(tmp_path):
    server = _server(tmp_path)
    task = server.create_task("贪吃蛇小游戏", "code", "用 HTML 写一个可玩的贪吃蛇，初始蛇长 3")
    assert task.title == "贪吃蛇小游戏"
    assert "初始蛇长 3" in task.instruction
    assert task.to_dict()["instruction"] == task.instruction


def test_page_has_instruction_and_log_collapse():
    from src.harness.webui_page import PAGE

    for anchor in ("newInstruction", "followInput", "followTask", "logSummary",
                   "toggleLogsCollapse", "setLogsCollapsed"):
        assert anchor in PAGE, anchor
