"""v1.3 执行节奏：分组计数器与 step_cache。"""
import json

from src.core import context as ctxmod
from src.core import netcheck
from src.core.rhythm import (GROUP_SIZE, LOOP_GROUPS, MAX_GROUPS, RoundRhythm,
                             StepCache)
from src.core.tools import (KIND_CLEAN, KIND_FINISH, KIND_READ, KIND_VERIFY,
                            KIND_WRITE, classify)
from src.core import config as cfgmod
from src.harness.loop import RalphLoop


def test_classify_is_pure_registry_lookup():
    assert classify("read_file") == KIND_READ
    assert classify("write_file") == KIND_WRITE
    assert classify("run_tests") == KIND_VERIFY
    assert classify("finish") == KIND_FINISH
    assert classify("delete_file") == KIND_CLEAN


def test_twelve_writes_make_one_full_group():
    rhythm = RoundRhythm()
    for _ in range(GROUP_SIZE):
        assert rhythm.record("write_file", effective_write=True) is None
    assert rhythm.groups[0].kind == "WRITE"
    assert rhythm.groups[0].count == GROUP_SIZE
    assert rhythm.groups[0].full


def test_three_full_same_kind_triggers_loop_detected():
    rhythm = RoundRhythm()
    reason = None
    for _ in range(GROUP_SIZE * LOOP_GROUPS):
        reason = rhythm.record("write_file", effective_write=True)
    assert reason == "loop_detected"
    assert len(rhythm.groups) == LOOP_GROUPS


def test_switching_kind_resets_loop_run():
    rhythm = RoundRhythm()
    for _ in range(GROUP_SIZE):
        rhythm.record("read_file")
    for _ in range(GROUP_SIZE):
        rhythm.record("run_tests")
    for _ in range(GROUP_SIZE):
        rhythm.record("read_file")
    assert rhythm.groups[-1].kind == "READ"
    # 不是连续三组同类，不能误判死循环
    assert rhythm.longest_same_run() == 1


def test_eight_dry_steps_is_stalled():
    """CHG-27 回归口径：8 步零有效写入就判 stalled，不等 8 个满组。"""
    rhythm = RoundRhythm()
    reason = None
    for index in range(8):
        reason = rhythm.record("read_file" if index % 2 == 0 else "run_tests")
    assert reason == "stalled"
    assert rhythm.calls == 8 and rhythm.dry_steps == 8


def test_healthy_writes_allow_continue_past_twelve_groups():
    """CHG-19：G12 之后只认窗口里的有效写入，不再靠放宽组数。"""
    from src.core.rhythm import STALL_WINDOW

    rhythm = RoundRhythm()
    reason = None
    # 持续"写 → 验"的换挡：窗口里始终有有效写入，就不该被组数掐断。
    for _ in range(MAX_GROUPS + STALL_WINDOW):
        reason = rhythm.record("write_file", effective_write=True)
        if reason:
            break
        reason = rhythm.record("run_tests")
        if reason:
            break
    assert reason is None
    assert len(rhythm.groups) > MAX_GROUPS


def test_writes_stop_then_eight_dry_steps_stalled():
    """有过写入后连续 8 步无有效写入 → stalled。"""
    from src.core.rhythm import STALL_WINDOW

    rhythm = RoundRhythm()
    for _ in range(MAX_GROUPS + STALL_WINDOW):
        rhythm.record("write_file", effective_write=True)
        rhythm.record("run_tests")
    reason = None
    for index in range((STALL_WINDOW + 2) * GROUP_SIZE):
        # 只读 / 只验，不再产生有效写入
        reason = rhythm.record("read_file" if index % 2 == 0 else "run_tests")
        if reason:
            break
    assert reason == "stalled"


def test_empty_write_does_not_count_as_effective():
    """+0 -0 的空写入不能当"还在干活"的证据（否则能刷换挡）。"""
    rhythm = RoundRhythm()
    reason = None
    for index in range((MAX_GROUPS + 2) * GROUP_SIZE):
        if index % 2 == 0:
            reason = rhythm.record("write_file", effective_write=False)
        else:
            reason = rhythm.record("run_tests")
        if reason:
            break
    assert reason == "stalled"


def test_step_cache_suppresses_same_content():
    cache = StepCache()
    args = {"path": "src/a.py"}
    assert cache.check("read_file", args, "sha-1", "success") is None
    assert "内容已在上文" in cache.check("read_file", args, "sha-1", "success")
    # 内容变了：必须重新给全文
    assert cache.check("read_file", args, "sha-2", "success") is None


def test_step_cache_clear_after_compaction():
    """原文被压缩成摘要后，不能再回“内容已在上文”。"""
    cache = StepCache()
    args = {"path": "src/a.py"}
    cache.check("read_file", args, "sha-1", "success")
    cache.clear()
    assert cache.check("read_file", args, "sha-1", "success") is None


def test_step_cache_never_suppresses_read_miss():
    cache = StepCache()
    args = {"path": "src/missing.py"}
    assert "路径不存在" in cache.check("read_file", args, "missing", "missing")
    assert "路径不存在" in cache.check("read_file", args, "missing", "missing")
    assert cache.misses == 1


def test_repair_history_drops_orphan_tool():
    """孤儿 tool 消息会让服务端直接 400，必须在发请求前去掉。"""
    messages = [
        {"role": "user", "content": "开始"},
        {"role": "tool", "tool_call_id": "missing", "content": "孤儿"},
        {"role": "assistant", "content": "好"},
    ]
    repaired = ctxmod.repair_history(messages)
    assert all(m.get("role") != "tool" for m in repaired)


def test_repair_history_adds_missing_tool_result():
    messages = [
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function",
             "function": {"name": "read_file", "arguments": "{}"}}]},
    ]
    repaired = ctxmod.repair_history(messages)
    assert repaired[-1]["role"] == "tool"
    assert repaired[-1]["tool_call_id"] == "c1"


def test_structural_400_is_detected():
    assert netcheck.is_structural_400(
        400, "role 'tool' must be a response to a preceding message with 'tool_calls'")
    assert not netcheck.is_structural_400(400, '{"error":{"message":"boom"}}')
    assert not netcheck.is_structural_400(429, "tool_calls")


def build_loop(tmp_path) -> RalphLoop:
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def test_loop_read_shortcut_uses_content_hash(tmp_path):
    """同一轮重复读：第二次回短提示；文件改了则重新给全文。"""
    loop = build_loop(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    target = ws / "a.txt"
    target.write_text("v1", encoding="utf-8")
    ctx = type("Ctx", (), {"workspace": ws, "cache": None})()
    loop._step_cache = StepCache()
    loop._round_reads = {}
    loop._round_writes = []

    assert loop._read_shortcut(ctx, "read_file", {"path": "a.txt"}) is None
    assert "内容已在上文" in loop._read_shortcut(ctx, "read_file", {"path": "a.txt"})
    target.write_text("v2", encoding="utf-8")
    assert loop._read_shortcut(ctx, "read_file", {"path": "a.txt"}) is None
