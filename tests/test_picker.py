"""路径选择：给不会填地址的用户一个按钮。"""
from src.harness import picker
from src.harness.webui_page import PAGE


def test_safe_initial_only_accepts_existing_dir(tmp_path):
    assert picker.safe_initial(tmp_path) == str(tmp_path)
    assert picker.safe_initial(tmp_path / "nope") == ""
    assert picker.safe_initial("") == ""


def test_quote_escapes_single_quote():
    assert picker._quote("a'b") == "'a''b'"


def test_page_has_path_buttons():
    for anchor in ("pickProject", "pickSubdir", "pickOpenFile", "选目录",
                   "打开文件"):
        assert anchor in PAGE, anchor
    assert "prompt('资源库目录" not in PAGE, "资源库不应再让人手填路径"
