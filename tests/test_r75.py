"""R75：真实 exe 任务 + BOM 文件局部修改。"""
from src.core import tools


def test_apply_patch_accepts_utf8_bom(tmp_path):
    (tmp_path / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8-sig")
    ctx = tools.ToolContext(workspace=tmp_path, role="single",
                            allowed_write_paths=["*"],
                            audit_path=tmp_path / "audit.jsonl")
    out = tools.execute_tool("apply_patch", {
        "path": "a.py", "old_string": "return 1", "new_string": "return 2"}, ctx)
    assert "已修改" in out or "已写入" in out
    assert "return 2" in (tmp_path / "a.py").read_text(encoding="utf-8")
