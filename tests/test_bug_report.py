"""结构化病历单（CHG-13）：按锚点提取 file:line / expected / actual。"""
from src.harness import bug_report

PYTEST_FAIL = """
=========================== short test summary info ===========================
FAILED tests/test_engine.py::test_mul - AssertionError: assert 7 == 12
=========================== 1 failed in 0.12s ===============================
----------------------------- Captured stdout ------------------------------
tests/test_engine.py:42: in test_mul
    assert calc_once("3*4") == 12
E   assert 7 == 12
E    +  where 7 = calc_once('3*4')
"""


def test_extract_pulls_file_line_and_values():
    items = bug_report.extract(PYTEST_FAIL)
    assert items, "锚点行一个都没抓到"
    first = items[0]
    assert first["file"] == "tests/test_engine.py"
    assert first["line"] == "42"
    assert first["expected"] == "12"
    assert first["actual"] == "7"


def test_render_uses_local_edit_wording():
    text = bug_report.render(bug_report.extract(PYTEST_FAIL))
    assert "[verify_failed · 病历单]" in text
    assert "file:" in text and "expected:" in text and "actual:" in text
    assert "局部修改" in text
    assert "不要重写整个文件" in text


def test_no_anchor_returns_empty():
    """不是断言失败（如命令写错）时不硬造病历单，否则误导模型。"""
    assert bug_report.build("命令不存在: definitely-not-a-command-xyz") == ""


def test_build_caps_items():
    many = "\n".join(
        f"FAILED tests/test_{i}.py::test_{i} - AssertionError: assert {i} == {i + 1}"
        for i in range(10))
    items = bug_report.extract(many)
    assert 0 < len(items) <= bug_report.MAX_ITEMS


def test_record_writes_blackboard_and_file(tmp_path):
    class Task:
        id = "T-1"
        title = "做计算器"

    text = bug_report.record(tmp_path, Task(), PYTEST_FAIL, tmp_path)
    assert "病历单" in text
    board = (tmp_path / ".harness" / "blackboard.md").read_text(encoding="utf-8")
    assert "test_engine.py" in board
    assert bug_report.load(tmp_path, "T-1") == text
    bug_report.clear(tmp_path, "T-1")
    assert bug_report.load(tmp_path, "T-1") == ""


def test_bug_report_is_appended_to_tail_user_message(tmp_path):
    """追加在末尾 user；system 逐字节不变（91% 前缀命中的前提）。"""
    import json

    from src.core import config as cfgmod
    from src.harness.loop import RalphLoop
    from src.harness.tasks import Task

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    loop = RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")
    task = Task("T-1", "做计算器", acceptance={"commands": ["python -m pytest -q"]})
    loop.pending_bug_report = "[verify_failed · 病历单]\nfile: tests/test_engine.py:42"
    ctx = type("Ctx", (), {"role": "single"})()

    loop._begin_round(task, ctx)
    assert loop.history[0]["role"] == "system"
    system_before = loop.history[0]["content"]
    assert loop.history[-1]["role"] == "user"
    assert "病历单" in loop.history[-1]["content"]
    # system 内容不含这份具体报错（强规则里出现"病历单"三个字是允许的）
    assert "tests/test_engine.py:42" not in system_before
