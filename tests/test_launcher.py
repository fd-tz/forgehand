"""一键启动：优先运行作品，README 只是最后兜底。"""
from src.core import export


def test_launcher_prefers_package_entry(tmp_path):
    (tmp_path / "snake").mkdir()
    (tmp_path / "snake" / "__main__.py").write_text("print('game')\n",
                                                    encoding="utf-8")
    (tmp_path / "README.md").write_text("# 说明\n", encoding="utf-8")
    launcher = export.ensure_launcher(tmp_path)
    text = launcher.read_text(encoding="gbk", errors="replace")
    assert "-m %%D" in text
    assert "__main__.py" in text
    assert 'echo 没有找到可运行入口' in text


def test_launcher_does_not_open_readme_first(tmp_path):
    (tmp_path / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# 说明\n", encoding="utf-8")
    text = export.ensure_launcher(tmp_path).read_text(encoding="gbk",
                                                      errors="replace")
    assert text.index("main.py") < text.index("README.md")


def test_launcher_docs_only_opens_folder(tmp_path):
    text = export.ensure_launcher(tmp_path, docs_only=True).read_text(
        encoding="gbk", errors="replace")
    assert "start \"\" \"%~dp0\"" in text
