"""单文件过大提示的回归测试。

背景：任务 T-003 在第 7 步写了个 13720 字符的 pages.py，
一步就把 100K 预算打穿 —— 不是预算不够，是单文件太大。

为什么用"提示"而不是"拒绝"：
    模型已经把 13720 字符生成完了，拒绝等于这些 token 全白花，
    而且它多半会原样重试一遍。让它在返回值里**看见**这条提示，
    下一步自然就拆了 —— 这是反馈，不是拦截。
"""
import pytest

from src.core.tools import (DEFAULT_MAX_FILE_CHARS, ToolContext, ToolError,
                            _split_hint, execute_tool)


def make_ctx(tmp_path):
    from src.core.cache import ResultCache

    return ToolContext(workspace=tmp_path / "ws", role="single",
                       cache=ResultCache(tmp_path / "cache", max_dir_mb=10),
                       sandbox_cfg={})


# ==================== 1. 过大提示 ====================

def test_oversized_file_gets_split_hint(tmp_path):
    ctx = make_ctx(tmp_path)
    out = execute_tool("write_file",
                       {"path": "src/big.py", "content": "x" * 20000}, ctx)
    assert "已写入" in out                      # 确实写进去了，没被拒
    assert "超过建议上限" in out
    assert "拆" in out
    assert (ctx.workspace / "src" / "big.py").is_file()


def test_normal_file_has_no_hint(tmp_path):
    ctx = make_ctx(tmp_path)
    out = execute_tool("write_file",
                       {"path": "src/ok.py", "content": "x" * 100}, ctx)
    assert "超过建议上限" not in out
    assert "已写入" in out


def test_limit_is_configurable(tmp_path):
    """上限可配：0 表示不限制。"""
    ctx = make_ctx(tmp_path)
    ctx.sandbox_cfg = {"max_file_chars": 50}
    out = execute_tool("write_file", {"path": "src/a.py", "content": "x" * 100}, ctx)
    assert "超过建议上限 50" in out

    ctx.sandbox_cfg = {"max_file_chars": 0}
    out = execute_tool("write_file", {"path": "src/b.py", "content": "x" * 100}, ctx)
    assert "超过建议上限" not in out


def test_default_limit_is_reasonable():
    """6000 字符 ≈ 150 行，够写一个职责单一的模块。"""
    assert 3000 <= DEFAULT_MAX_FILE_CHARS <= 12000


# ==================== 2. 拆分建议要具体 ====================

def test_split_hint_gives_concrete_names():
    """说"拆成多个模块"太空泛 —— 给个文件名例子它才知道怎么组织。"""
    assert "pages_part1" in _split_hint("src/snake/pages.py")
    assert "pages_part2" in _split_hint("src/snake/pages.py")


def test_split_hint_keeps_directory():
    hint = _split_hint("src/snake/pages.py")
    assert hint.startswith("src/snake/")


def test_split_hint_for_bare_filename():
    hint = _split_hint("main.py")
    assert not hint.startswith("/")
    assert "main_part1.py" in hint


def test_split_hint_keeps_extension():
    assert _split_hint("a/b.md").endswith(".md")


# ==================== 3. 提示不破坏原有约束 ====================

def test_permission_still_enforced_with_hint(tmp_path):
    """加了提示逻辑不能顺手把权限检查放过去。"""
    ctx = make_ctx(tmp_path)
    ctx.role = "Coder"
    with pytest.raises(ToolError, match="不能写|无权写入"):
        execute_tool("write_file",
                     {"path": "tests/big.py", "content": "x" * 20000}, ctx)


def test_hint_does_not_break_sensitive_guard(tmp_path):
    ctx = make_ctx(tmp_path)
    with pytest.raises(ToolError):
        execute_tool("write_file", {"path": ".env", "content": "x" * 20000}, ctx)


# ==================== 4. prompt 里写明了规则 ====================

def test_prompts_mention_splitting():
    """光有工具提示不够 —— 动手前就得知道要拆，否则大文件已经生成了。"""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    targets = [
        root / ".harness/prompts/code_agent.md",
        root / "src/prompts/roles/coder.md",
        root / "src/prompts/single_agent.md",
    ]
    for path in targets:
        assert path.is_file(), f"缺少 {path}"
        text = path.read_text(encoding="utf-8")
        assert "6000" in text, f"{path.name} 没写明单文件上限"
        assert "拆" in text, f"{path.name} 没提拆分"


def test_planner_splits_by_file_boundary():
    """Planner 也要按文件边界拆 —— 子任务本身就该产出少量文件。"""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    text = (root / "src/prompts/roles/planner.md").read_text(encoding="utf-8")
    assert "文件边界" in text
    assert "6000" in text
