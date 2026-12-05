"""结构化黑板：三栏交接与机械记录。"""
from src.harness.blackboard import Blackboard
from src.harness.tasks import Task


def test_blackboard_records_done_and_blocked(tmp_path):
    board = Blackboard(tmp_path)
    board.record(Task("T-1", "完成任务"), "全部通过", True, None)
    board.record(Task("T-2", "阻塞任务"), "测试红了", False,
                 {"reason": "verify_failed", "suggestions": ["先跑最小复现"]})
    data = board.read()
    assert any("T-1 done" in line for line in data["当前结论"])
    assert any("T-2" in line for line in data["未决问题"])
    assert any("先跑最小复现" in line for line in data["下一步接口"])


def test_blackboard_keeps_history_and_is_markdown(tmp_path):
    board = Blackboard(tmp_path)
    board.append("当前结论", "- 第一条")
    board.append("当前结论", "- 第二条")
    text = board.path.read_text(encoding="utf-8")
    assert "# 黑板" in text and "## 当前结论" in text
    assert text.count("- 第一条") == 1 and text.count("- 第二条") == 1
