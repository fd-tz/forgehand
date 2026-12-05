"""Reviewer 独立验收 + 日志 + 单一写者 的测试。

核心要防的是 A3：diff 被截断后模型照样输出 LGTM，
最后一道质量关在最需要它的时候静默失效。
"""
import json
import time

import pytest

from src.core import logger as logmod
from src.core import review
from src.core.tools import ToolContext, ToolError, execute_tool


# ==================== 1. 分片 ====================

def test_empty_diff_gives_no_chunks():
    assert review.split_diff("") == []
    assert review.split_diff("   \n  ") == []


def test_split_keeps_file_boundaries():
    """分片必须按文件边界切，不能把一个文件劈成两半。

    硬按字符切会让两片各自都不完整，模型反而更容易误判。
    """
    diff = ("--- a/one.py\n+++ b/one.py\n+def one(): pass\n"
            "--- a/two.py\n+++ b/two.py\n+def two(): pass\n")
    chunks = review.split_diff(diff, max_chars=40)
    assert len(chunks) >= 2
    # 每片都以文件头开头，不会被切在半行上
    for chunk in chunks:
        assert chunk.startswith(("---", "diff --git")), f"片起点异常: {chunk[:30]!r}"


def test_large_diff_is_split_not_truncated():
    """大 diff 是分片，不是截断 —— 截断会静默丢掉后半部分。"""
    files = "".join(
        f"--- a/f{i}.py\n+++ b/f{i}.py\n" + "".join(f"+line {j}\n" for j in range(30))
        for i in range(10))
    chunks = review.split_diff(files, max_chars=400)
    assert len(chunks) > 1, "大 diff 应该被分片"
    joined = "".join(chunks)
    # 内容总量必须守恒 —— 分片不是截断，一个字符都不能少
    assert len(joined) == len(files)


def test_split_beyond_max_chunks_is_detectable():
    """分片数超过 MAX_CHUNKS 时，被调用方能据此判出 partial。

    这个测试锁的是"分片数可数"这个前提 —— 要是哪天改成分片后仍强行
    全审，coverage 就永远算不出 partial，A3 又失效了。
    """
    files = "".join(
        f"--- a/f{i}.py\n+++ b/f{i}.py\n" + "".join(f"+line {j}\n" for j in range(20))
        for i in range(40))
    chunks = review.split_diff(files, max_chars=300)
    assert len(chunks) > review.MAX_CHUNKS
    # 只取前 MAX_CHUNKS 片 → 未审完 → partial
    merged = review.aggregate([
        review.ReviewResult(verdict="approved", coverage="full")
        for _ in chunks[:review.MAX_CHUNKS]])
    merged.chunks_total = len(chunks)
    merged.chunks_reviewed = review.MAX_CHUNKS
    assert merged.chunks_reviewed < merged.chunks_total
    merged.coverage = "partial"
    assert merged.approved is False


# ==================== 2. 解析与 coverage ====================

def test_lgtm_with_full_coverage_approves():
    data = '{"verdict": "LGTM", "coverage": "full", "summary": "没问题"}'
    result = review.parse_review(data, chunks_total=1, chunks_reviewed=1)
    assert result.approved is True


def test_lgtm_with_partial_coverage_is_rejected():
    """A3 核心：没审全就不能批。这是本模块存在的全部理由。"""
    data = '{"verdict": "LGTM", "coverage": "partial", "summary": "看着还行"}'
    result = review.parse_review(data, chunks_total=5, chunks_reviewed=2)
    assert result.verdict == "approved"      # 模型确实说了 LGTM
    assert result.approved is False          # 但没审全，不放行


def test_missing_coverage_falls_back_to_actual_chunks():
    """不声明 coverage 时按实际审查片数算 —— 防"只审一片却说全审了"。"""
    data = '{"verdict": "approved", "summary": "ok"}'
    result = review.parse_review(data, chunks_total=4, chunks_reviewed=1)
    assert result.coverage == "partial"
    assert result.approved is False


def test_unparsable_output_is_treated_as_not_reviewed():
    """拿不到结论时默认是"没审过"，绝不默认是"通过"。"""
    result = review.parse_review("我觉得挺好的，就这样吧")
    assert result.coverage == "none"
    assert result.approved is False


def test_empty_output_is_not_approval():
    result = review.parse_review("")
    assert result.coverage == "none"
    assert result.approved is False


def test_blocker_blocks_approval_even_with_full_coverage():
    data = json.dumps({
        "verdict": "approved", "coverage": "full", "summary": "有一个致命问题",
        "findings": [{"file": "a.py", "severity": "blocker", "comment": "空实现"}],
    })
    result = review.parse_review(data, chunks_total=1, chunks_reviewed=1)
    assert result.approved is False
    assert len(result.blockers) == 1


def test_json_in_code_fence_is_parsed():
    data = '```json\n{"verdict": "approved", "coverage": "full"}\n```'
    result = review.parse_review(data, chunks_total=1, chunks_reviewed=1)
    assert result.approved is True


def test_invalid_severity_defaults_to_minor():
    data = json.dumps({"verdict": "approved", "coverage": "full",
                       "findings": [{"file": "a.py", "severity": "宇宙级"}]})
    result = review.parse_review(data, chunks_total=1, chunks_reviewed=1)
    assert result.findings[0].severity == "minor"


# ==================== 3. 聚合取最差 ====================

def test_aggregate_takes_worst_coverage():
    full = review.ReviewResult(verdict="approved", coverage="full")
    partial = review.ReviewResult(verdict="approved", coverage="partial")
    merged = review.aggregate([full, partial])
    assert merged.coverage == "partial"
    assert merged.approved is False


def test_aggregate_takes_worst_verdict():
    ok = review.ReviewResult(verdict="approved", coverage="full")
    bad = review.ReviewResult(verdict="changes_requested", coverage="full")
    assert review.aggregate([ok, bad]).approved is False


def test_aggregate_merges_findings():
    a = review.ReviewResult(coverage="full", verdict="approved", findings=[
        review.ReviewFinding(file="a.py", severity="minor")])
    b = review.ReviewResult(coverage="full", verdict="approved", findings=[
        review.ReviewFinding(file="b.py", severity="blocker")])
    merged = review.aggregate([a, b])
    assert len(merged.findings) == 2
    assert merged.approved is False      # blocker 拦住


def test_aggregate_empty_is_none():
    assert review.aggregate([]).coverage == "none"


# ==================== 4. 报告可读 ====================

def test_report_shows_coverage_and_blockers():
    result = review.ReviewResult(
        coverage="partial", verdict="approved", chunks_total=6,
        chunks_reviewed=2, summary="只看了前两片",
        findings=[review.ReviewFinding(file="a.py", severity="blocker",
                                       comment="空实现")])
    text = result.report()
    assert "未通过" in text
    assert "partial" in text
    assert "空实现" in text


# ==================== 5. 单一写者令牌 ====================

def test_writer_token_blocks_second_writer(tmp_path):
    """令牌被别人持有时的写入必须被拒 —— 防并发写冲突。"""
    ctx = ToolContext(workspace=tmp_path, role="Tester", writer="Coder",
                      single_writer=True, audit_path=tmp_path / "a.jsonl")
    with pytest.raises(ToolError, match="写者令牌"):
        execute_tool("write_file", {"path": "tests/x.py", "content": "x"}, ctx)


def test_writer_can_write_when_holding_token(tmp_path):
    ctx = ToolContext(workspace=tmp_path, role="Coder", writer="Coder",
                      single_writer=True, audit_path=tmp_path / "a.jsonl")
    assert "已写入" in execute_tool(
        "write_file", {"path": "src/a.py", "content": "x"}, ctx)


def test_no_writer_token_allows_role_check_only(tmp_path):
    """没设令牌时退化为纯角色权限 —— 兼容不启用 single_writer 的场景。"""
    ctx = ToolContext(workspace=tmp_path, role="Coder", writer="",
                      single_writer=True, audit_path=tmp_path / "a.jsonl")
    assert "已写入" in execute_tool(
        "write_file", {"path": "src/a.py", "content": "x"}, ctx)
    with pytest.raises(ToolError, match="不能写|无权写入"):
        execute_tool("write_file", {"path": "tests/a.py", "content": "x"}, ctx)


def test_single_writer_disabled_skips_token_check(tmp_path):
    ctx = ToolContext(workspace=tmp_path, role="Tester", writer="Coder",
                      single_writer=False, audit_path=tmp_path / "a.jsonl")
    assert "已写入" in execute_tool(
        "write_file", {"path": "tests/x.py", "content": "x"}, ctx)


# ==================== 6. 日志 ====================

def test_logger_writes_jsonl(tmp_path):
    log = logmod.RunLogger(tmp_path / "logs", enabled=True)
    log.info("round_start", "开始执行", task_id="T-1", role="Coder")
    log.error("abort", "撞上限", task_id="T-1")
    log.close()

    lines = (tmp_path / "logs").glob("*.jsonl")
    content = "".join(p.read_text(encoding="utf-8") for p in lines)
    assert "round_start" in content
    assert "撞上限" in content


def test_logger_respects_level(tmp_path):
    log = logmod.RunLogger(tmp_path / "logs", level="WARN", enabled=True)
    log.info("x", "不该被记录")
    log.warn("y", "该被记录")
    log.close()
    content = "".join(p.read_text(encoding="utf-8")
                      for p in (tmp_path / "logs").glob("*.jsonl"))
    assert "不该被记录" not in content
    assert "该被记录" in content


def test_logger_summary_lists_timeline(tmp_path):
    log = logmod.RunLogger(tmp_path / "logs", enabled=True)
    log.info("round_start", "开始", task_id="T-1", role="Coder")
    assert "T-1" in log.summary()
    assert "Coder" in log.summary()


def test_logger_renders_html(tmp_path):
    """可视化：出一份单文件 HTML，离线能看。"""
    log = logmod.RunLogger(tmp_path / "logs", enabled=True)
    log.info("round_start", "开始执行 <测试>", task_id="T-1", role="Coder")
    log.error("abort", "撞了上限", task_id="T-1")
    path = log.render_html()

    assert path.is_file()
    body = path.read_text(encoding="utf-8")
    assert "Forgehand" in body
    assert "T-1" in body
    # 必须转义，否则用户内容里的尖括号会破坏页面
    assert "&lt;测试&gt;" in body


def test_logger_disabled_writes_nothing(tmp_path):
    log = logmod.RunLogger(tmp_path / "logs", enabled=False)
    log.info("x", "不记录")
    assert not any((tmp_path / "logs").glob("*.jsonl"))


def test_logger_cleanup_removes_old(tmp_path):
    log = logmod.RunLogger(tmp_path / "logs", enabled=True)
    log.info("x", "旧日志")
    log.close()
    old = next((tmp_path / "logs").glob("*.jsonl"))
    # 把 mtime 改成 100 天前
    import os
    os.utime(old, (time.time() - 100 * 86400, time.time() - 100 * 86400))
    assert log.cleanup(max_days=14) == 1
    assert not old.exists()
