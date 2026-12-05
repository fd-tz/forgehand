"""P4 Hook：任务前 / 后的 .py 脚本。"""
from pathlib import Path

from src.core import hooks


def make_hook(root: Path, stage: str, code: str) -> None:
    folder = root / ".harness" / "hooks"
    folder.mkdir(parents=True)
    (folder / f"{stage}.py").write_text(code, encoding="utf-8")


def test_missing_hook_is_a_noop(tmp_path):
    ok, out = hooks.run(tmp_path, "pre_task", tmp_path)
    assert ok is True and out == ""


def test_python_hook_passes_and_sees_env(tmp_path):
    make_hook(tmp_path, "pre_task",
              "import os, sys\n"
              "assert os.environ['FORGEHAND_TASK_ID'] == 'T-1'\n"
              "print('hook-ok')\n")
    ok, out = hooks.run(tmp_path, "pre_task", tmp_path, "T-1")
    assert ok is True and "hook-ok" in out


def test_python_hook_failure_returns_output(tmp_path):
    make_hook(tmp_path, "pre_task", "import sys\nprint('boom')\nsys.exit(3)\n")
    ok, out = hooks.run(tmp_path, "pre_task", tmp_path, "T-1")
    assert ok is False and "boom" in out
