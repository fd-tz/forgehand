"""测试发现与验收命令自动补齐。"""
import json

from src.core import config as cfgmod
from src.harness import discovery
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_discovers_src_tests_directory(tmp_path):
    (tmp_path / "src" / "tests").mkdir(parents=True)
    (tmp_path / "src" / "tests" / "test_a.py").write_text("def test_a(): pass\n",
                                                          encoding="utf-8")
    command = discovery.discover_test_command(tmp_path)
    assert command == "python -m pytest src/tests -q"


def test_reads_pytest_testpaths(tmp_path):
    (tmp_path / "tests" / "unit").mkdir(parents=True)
    (tmp_path / "tests" / "unit" / "test_a.py").write_text("def test_a(): pass\n",
                                                           encoding="utf-8")
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\ntestpaths = tests/unit\n", encoding="utf-8")
    assert discovery.discover_test_command(tmp_path) == "python -m pytest tests/unit -q"


def test_root_level_tests_use_plain_pytest(tmp_path):
    (tmp_path / "test_a.py").write_text("def test_a(): pass\n", encoding="utf-8")
    assert discovery.discover_test_command(tmp_path) == "python -m pytest -q"


def test_no_tests_returns_none(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    assert discovery.discover_test_command(tmp_path) is None


def test_command_with_missing_path_is_flagged(tmp_path):
    assert discovery.command_looks_wrong("python -m pytest tests/ -q", tmp_path)
    (tmp_path / "src" / "tests").mkdir(parents=True)
    assert not discovery.command_looks_wrong(
        "python -m pytest src/tests -q", tmp_path)


def test_planner_children_acceptance_is_autofilled(tmp_path):
    loop = build_loop(tmp_path)
    child = Task("T-1-1", "x", acceptance={"commands": ["python -m pytest tests/ -q"]})
    loop.tasks.add(child)
    ws = loop.workspace_for(child)
    (ws / "src" / "tests").mkdir(parents=True, exist_ok=True)
    (ws / "src" / "tests" / "test_x.py").write_text("def test_x(): pass\n",
                                                    encoding="utf-8")
    loop._autofill_acceptance([child])
    assert child.acceptance["commands"] == ["python -m pytest src/tests -q"]


def test_missing_commands_are_filled(tmp_path):
    loop = build_loop(tmp_path)
    child = Task("T-1-2", "x", acceptance={"assert_points": ["a"]})
    loop.tasks.add(child)
    ws = loop.workspace_for(child)
    (ws / "tests").mkdir(parents=True, exist_ok=True)
    (ws / "tests" / "test_y.py").write_text("def test_y(): pass\n", encoding="utf-8")
    loop._autofill_acceptance([child])
    assert child.acceptance["commands"] == ["python -m pytest tests -q"]
    assert child.acceptance["assert_points"] == ["a"]
