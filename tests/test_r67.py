"""R67：接手已有项目 + 主题。"""
from src.harness import project_map


def test_project_map_scan(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("x=1", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_a(): pass", encoding="utf-8")
    (tmp_path / "README.md").write_text("# hi", encoding="utf-8")
    info = project_map.scan(tmp_path)
    assert info["files"] == 3
    assert "main.py" in info["entries"] or "README.md" in info["entries"]
    assert "入口" in project_map.markdown(info)


def test_page_has_themes_and_project_map():
    from src.harness.webui_page import PAGE
    for anchor in ("analyzeProject", "/api/project-map", "mapModal", "接手已有项目",
                   'value="steel"', 'value="paper"', 'value="forge"'):
        assert anchor in PAGE, anchor
