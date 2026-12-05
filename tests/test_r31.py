"""R31：有效写入第三判据（指纹）与 audit dup。"""
import json
from pathlib import Path

from src.core import config as cfgmod
from src.core.tools import ToolContext, _audit
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_same_fingerprint_is_not_effective_write(tmp_path):
    loop = build_loop(tmp_path)
    task = Task("T-1", "x", acceptance={"commands": []})
    loop._current_task = task
    ctx = type("Ctx", (), {"role": "single", "workspace": tmp_path,
                           "allowed_write_paths": ["src/"], "last_meta": {},
                           "cache": None})()
    loop._begin_round(task, ctx)
    ctx.last_meta = {"tool": "write_file", "kind": "WRITE", "file": "src/a.py",
                     "delta_add": 5, "delta_del": 0, "hash": "same"}
    loop._record_activity("write_file", {"path": "src/a.py"}, "ok", ctx)
    loop._record_activity("write_file", {"path": "src/a.py"}, "ok", ctx)
    assert loop._round_rhythm.effective_writes == 1


def test_audit_dup_flag(tmp_path):
    ctx = ToolContext(workspace=tmp_path, role="single", externalize_threshold=2000,
                      audit_path=tmp_path / "audit.jsonl")
    ctx.last_meta = {"tool": "read_file", "kind": "READ", "file": "a.py",
                     "delta_add": 0, "delta_del": 0}
    _audit(ctx, "read_file", {"path": "a.py"}, "内容已在上文", 0, dup=True)
    entry = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert entry["dup"] is True
    for key in ("kind", "file", "content_hash", "hole", "delta", "dup"):
        assert key in entry


def test_dup_audit_does_not_inherit_previous_meta(tmp_path):
    loop = build_loop(tmp_path)
    ctx = ToolContext(workspace=tmp_path, role="single", externalize_threshold=2000,
                      audit_path=tmp_path / "audit.jsonl")
    ctx.last_meta = {"tool": "write_file", "kind": "WRITE", "file": "src/b.py",
                     "delta_add": 5, "delta_del": 0, "hash": "b"}
    loop._log_tool_call("read_file", {"path": "src/a.py"}, ctx, dup=True)
    entry = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8"))
    assert entry["dup"] is True
    assert entry["kind"] == "READ" and entry["file"] == "src/a.py"
    assert entry["delta"] == "0/0"


def test_writing_export_uses_task_workspace(tmp_path, monkeypatch):
    """写作导出必须看任务工作区，而不是 UI 项目根（真实事故：导出找不到 .md）。"""
    from src.core import config as cfgmod
    from src.core import export as export_mod
    from src.harness.tasks import Task
    from src.harness.webui import UIServer

    project = tmp_path / "proj"
    project.mkdir()
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    server = UIServer(tmp_path, conf, project=project, port=0)
    task = Task("T-1", "写一篇文章", profile="writing", status="done")
    server.store.add(task)
    server.store.save()
    ws = tmp_path / ".worktrees" / "T-1"
    ws.mkdir(parents=True)
    (ws / "article.md").write_text("# 正文\n", encoding="utf-8")
    (ws / "README.md").write_text("# 说明\n", encoding="utf-8")
    monkeypatch.setattr(export_mod, "detect_desktop", lambda: desktop)
    result = server.export_outputs("T-1")
    assert result["files"] == 1
    target = Path(result["target"])
    assert (target / "article.md").read_text(encoding="utf-8") == "# 正文\n"
    assert not (target / "README.md").exists()
