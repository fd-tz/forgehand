"""TDD：预期红 / 实现缺陷红 / Tester 先行。"""
import json
from types import SimpleNamespace

from src.core import config as cfgmod
from src.harness import tdd
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path, tdd_on: bool = True) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["export"]["enabled"] = False
    conf["rework"]["tdd"] = tdd_on
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_expected_red_only_for_assertions():
    assert tdd.expected_red("Tester", "AssertionError: assert 1 == 2")
    assert not tdd.expected_red("Tester", "SyntaxError: invalid syntax")
    assert not tdd.expected_red("Coder", "AssertionError: assert 1 == 2")


def test_tester_runs_before_coder_and_coder_depends_on_it():
    coder = Task("T-1", "实现", assignee="Coder")
    tester = Task("T-2", "写测试", assignee="Tester")
    ordered = tdd.order_children([coder, tester])
    assert [item.id for item in ordered] == ["T-2", "T-1"]
    assert "T-2" in coder.depends_on


def test_verify_treats_tester_assertion_as_expected_red(tmp_path):
    loop = build_loop(tmp_path)
    loop.last_ctx = SimpleNamespace(role="Tester")
    task = Task("T-1", "x", acceptance={"commands": ["python -m pytest -q"]})
    loop._run_verify_command = lambda command, ws: (
        False, "FAILED tests/test_a.py::test_x - AssertionError: assert 1 == 2")
    ok, output = loop._verify(task, tmp_path)
    assert ok is True
    assert "预期红" in output


def test_coder_assertion_is_not_expected_red(tmp_path):
    loop = build_loop(tmp_path)
    loop.last_ctx = SimpleNamespace(role="Coder")
    task = Task("T-1", "x", acceptance={"commands": ["python -m pytest -q"]})
    loop._run_verify_command = lambda command, ws: (
        False, "FAILED tests/test_a.py::test_x - AssertionError: assert 1 == 2")
    ok, _ = loop._verify(task, tmp_path)
    assert ok is False


def test_tdd_is_off_by_default():
    assert cfgmod.DEFAULT_CONFIG["rework"]["tdd"] is False
