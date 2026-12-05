"""R76：Diff 基线、审阅、拒绝回滚。"""
from src.harness import versions


def test_diff_and_reject_modified(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    (ws / "a.py").write_text("x=1\n", encoding="utf-8")
    versions.capture_baseline(tmp_path, "T-1", ws, "a.py")
    (ws / "a.py").write_text("x=2\n", encoding="utf-8")
    rows = versions.diff_task(tmp_path, "T-1", ws)
    assert rows[0]["status"] == "modified" and "+x=2" in rows[0]["diff"]
    versions.rollback_baseline(tmp_path, "T-1", ws)
    assert (ws / "a.py").read_text(encoding="utf-8") == "x=1\n"


def test_diff_added_and_reject_deletes(tmp_path):
    ws = tmp_path / "ws"; ws.mkdir()
    versions.capture_baseline(tmp_path, "T-2", ws, "new.py")
    (ws / "new.py").write_text("y=1\n", encoding="utf-8")
    rows = versions.diff_task(tmp_path, "T-2", ws)
    assert rows[0]["status"] == "added"
    versions.rollback_baseline(tmp_path, "T-2", ws)
    assert not (ws / "new.py").exists()


def test_page_has_diff_review():
    from src.harness.webui_page import PAGE
    for anchor in ("diffModal", "diffBody", "/api/diff", "rejectDiff"):
        assert anchor in PAGE, anchor
