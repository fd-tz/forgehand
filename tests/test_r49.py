"""R49：作品导出只带作品文件，不带应用/harness 杂项。"""
from pathlib import Path

from src.core import export


def test_export_skips_internal_files_and_dirs(tmp_path):
    workspace = tmp_path / "ws"
    (workspace / "docs").mkdir(parents=True)
    (workspace / "docs" / "article.md").write_text("# 小说\n", encoding="utf-8")
    (workspace / ".harness").mkdir()
    (workspace / ".harness" / "tasks.json").write_text("{}", encoding="utf-8")
    (workspace / "使用说明.txt").write_text("内部说明", encoding="utf-8")
    (workspace / "version.txt").write_text("2.4.0", encoding="utf-8")
    desk = tmp_path / "desk"
    desk.mkdir()

    result = export.export_to_desktop(workspace, "T-1", "写小说",
                                      desktop_dir=str(desk))
    assert result.ok, result.message
    target = Path(result.target)
    assert (target / "docs" / "article.md").is_file()
    assert not (target / "使用说明.txt").exists()
    assert not (target / "version.txt").exists()
    assert not (target / ".harness").exists()
