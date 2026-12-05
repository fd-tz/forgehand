"""验收失败分类：病历要能说清类型、定位、下一步。"""
import json

from src.core import config as cfgmod
from src.harness import failure
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def test_classify_syntax_error_with_location():
    output = 'File "src/a.py", line 7\n    def f(:\nSyntaxError: invalid syntax'
    kind, hint, where = failure.classify(output)
    assert kind == "syntax"
    assert where == "src/a.py:7"
    assert "语法" in hint


def test_classify_missing_module():
    kind, hint, _ = failure.classify("ModuleNotFoundError: No module named 'requests'")
    assert kind == "missing_dependency"
    assert "依赖" in hint


def test_classify_wrong_test_path():
    kind, hint, _ = failure.classify(
        "ERROR: file or directory not found: tests/\nno tests ran")
    assert kind == "collection"
    assert "测试路径" in hint


def test_describe_keeps_raw_output():
    text = failure.describe("ModuleNotFoundError: No module named 'yaml'")
    assert "失败分类" in text
    assert "missing_dependency" in text
    assert "No module named 'yaml'" in text


def test_no_traceback_failure_gets_a_report(tmp_path):
    loop = RalphLoop(json.loads(json.dumps(cfgmod.DEFAULT_CONFIG)), tmp_path,
                     "sk-test", prompt_path=None)
    task = Task("T-1", "x", acceptance={"commands": ["python -m pytest -q"]})
    loop.tasks.add(task)
    loop.tasks.change_status("T-1", "in_progress")
    loop._finalize_task(task, tmp_path, False, None, "验收失败",
                        "ModuleNotFoundError: No module named 'yaml'")
    assert "失败分类" in loop.pending_bug_report
    assert "missing_dependency" in loop.pending_bug_report
