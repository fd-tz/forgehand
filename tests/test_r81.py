"""R81：内容型 single 任务无验收命令时按产出收尾。"""
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def _loop(tmp_path):
    import json
    from src.core import config as cfgmod
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "."
    (tmp_path / "prompt.md").write_text("x", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_single_with_output_finishes_without_commands(tmp_path):
    loop = _loop(tmp_path)
    (tmp_path / "docs").mkdir(); (tmp_path / "docs/article.md").write_text("content", encoding="utf-8")
    task = Task("T-1", "写文章", assignee="single",
                acceptance={"commands": [], "assert_points": ["文章完成"]})
    ok, out = loop._verify(task)
    assert ok is True and "人工复核" in out


def test_single_empty_project_still_fails(tmp_path):
    loop = _loop(tmp_path)
    task = Task("T-2", "写文章", assignee="single",
                acceptance={"commands": [], "assert_points": ["文章完成"]})
    ok, out = loop._verify(task)
    assert ok is False and "没有配置验收命令" in out
