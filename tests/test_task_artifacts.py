"""任务成果：不翻代码也能看作品，代码可选。"""
import json

import pytest

from src.core import config as cfgmod
from src.harness import artifacts
from src.harness.tasks import Task, TaskStore


def make(tmp_path):
    config = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    config["workspace"] = "./.worktrees/task-001"
    store = TaskStore(tmp_path / ".harness" / "tasks.json")
    task = Task("T-1", "做一个小游戏", acceptance={"commands": []})
    store.add(task)
    ws = tmp_path / ".worktrees" / "T-1"
    (ws / "assets").mkdir(parents=True)
    (ws / "index.html").write_text("<canvas></canvas>", encoding="utf-8")
    (ws / "assets" / "a.png").write_text("png", encoding="utf-8")
    (ws / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (ws / "article.md").write_text("# 小小说\n\n从前有座山。\n", encoding="utf-8")
    return config, store, task, ws


def test_describe_finds_preview_and_code(tmp_path):
    config, store, task, _ws = make(tmp_path)
    info = artifacts.describe(tmp_path, config, task, store)
    assert info["preview"] == "index.html"
    assert info["image"] == "assets/a.png"
    assert info["code"] == "main.py"
    assert info["doc"] == "article.md"
    assert info["counts"]["all"] >= 3


def test_preview_only_static(tmp_path):
    config, store, task, _ws = make(tmp_path)
    body, content_type = artifacts.preview_file(tmp_path, config, task, store,
                                                "index.html")
    assert b"canvas" in body and "text/html" in content_type
    with pytest.raises(ValueError):
        artifacts.preview_file(tmp_path, config, task, store, "main.py")
    with pytest.raises(ValueError):
        artifacts.preview_file(tmp_path, config, task, store, "../x.html")


def test_read_code_returns_content(tmp_path):
    config, store, task, _ws = make(tmp_path)
    data = artifacts.read_code(tmp_path, config, task, store, "main.py")
    assert data["path"] == "main.py"
    assert "print" in data["content"]


def test_page_has_human_friendly_actions():
    from src.harness.webui_page import PAGE

    for anchor in ("看作品", "打开文件夹", "看代码", "技术细节", "作品预览",
                   "plainReason", "viewWork", "viewCode", "自动验收没通过"):
        assert anchor in PAGE, anchor


def test_workspace_falls_back_to_project_without_worktrees(tmp_path):
    """UI 直接打开项目、任务写在项目根（无 .worktrees）时不能 WinError 2。"""
    config, store, _task, _ws = make(tmp_path)
    task = Task("T-2", "写文章", acceptance={"commands": []})
    store.add(task)
    project = tmp_path / "proj"
    (project / "docs").mkdir(parents=True)
    (project / "docs" / "article.md").write_text("# 文章\n", encoding="utf-8")
    info = artifacts.describe(tmp_path, config, task, store, project)
    assert info["workspace"] == str(project.resolve())
    assert info["doc"] == "docs/article.md"
