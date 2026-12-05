"""界面细节守卫：ID 唯一、按钮都有函数、布局不靠写死高度。"""
import re
from collections import Counter

from src.harness.webui_page import PAGE


def test_no_duplicate_ids():
    ids = re.findall(r'id="([^"]+)"', PAGE)
    dup = [key for key, count in Counter(ids).items() if count > 1]
    assert not dup, f"重复 id: {dup}"


def test_every_onclick_handler_exists():
    calls = set(re.findall(r'on(?:click|change)="([A-Za-z_$][\w$]*)\(', PAGE))
    funcs = set(re.findall(r'function ([A-Za-z_$][\w$]*)\s*\(', PAGE))
    missing = sorted(calls - funcs)
    assert not missing, f"按钮指向不存在的函数: {missing}"


def test_layout_uses_flex_not_fixed_pixel_calc():
    assert "height:calc(100vh - 57px" not in PAGE
    assert "height:100vh" in PAGE and "flex-direction:column" in PAGE
    assert "flex:1;min-height:0" in PAGE


def test_horizontal_splitter_only_covers_editor_column():
    """横向分隔条不能横穿左侧栏 —— 那会在任务卡片上画一条黑线。"""
    assert ".dragBottom{grid-column:3;" in PAGE
    assert ".dragBottom{grid-column:1/4;" not in PAGE


def test_header_actions_are_grouped_not_overflowing():
    assert "class=\"more\"" in PAGE and "更多" in PAGE
    for label in ("连续跑", "侧栏", "日志", "全屏", "使用说明", "刷新"):
        assert label in PAGE


def test_subdir_picker_converts_to_relative():
    assert "async function pickSubdir()" in PAGE
    assert "startsWith(root.toLowerCase())" in PAGE
    assert 'onclick="pickDir()"' not in PAGE
