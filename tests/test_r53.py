"""R53：开跑前预检——项目没代码时挡住「改代码」任务。"""
from src.harness import preflight
from src.harness.tasks import Task


def _task(title="把蛇初始长度从 3 改成 6", profile="code"):
    return Task("T-1", title, profile=profile)


def test_blocks_modify_task_in_empty_project(tmp_path):
    problem = preflight.check(_task(), tmp_path)
    assert "没有找到可修改的源码" in problem or "程序目录" in problem
    assert "不会进入 Planner" in problem


def test_allows_when_code_exists(tmp_path):
    (tmp_path / "snake.py").write_text("x = 1\n", encoding="utf-8")
    assert preflight.check(_task(), tmp_path) == ""


def test_writing_task_not_guarded(tmp_path):
    task = Task("T-2", "写一篇文章", profile="writing")
    assert preflight.check(task, tmp_path) == ""


def test_app_folder_message(tmp_path):
    (tmp_path / "Forgehand.exe").write_bytes(b"x")
    problem = preflight.check(_task(), tmp_path)
    assert "程序目录" in problem
