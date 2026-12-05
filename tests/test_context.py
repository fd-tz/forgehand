"""上下文工程测试：MLA 压缩 + MoE 稀疏激活 + RL 经验沉淀。

三件事分别对应 DeepSeek 的三个思路，但借的是**哲学**不是结构：
    MLA  → 用紧凑表示承载同样信息，而不是丢弃
    MoE  → 不是所有东西都进上下文，只激活相关的
    RL   → 能力从自身经验长出，而非靠人手工堆 prompt
"""
import json


from src.core import config as cfgmod
from src.core import context as ctx
from src.core.llm import ChatResult
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path):
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    conf["export"]["enabled"] = False
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test", prompt_path=tmp_path / "prompt.md")


def acceptance():
    return {"commands": ["python -m pytest tests/ -q"], "assert_points": ["x"]}


# ==================== 1. MLA：压缩不丢失 ====================

def test_summarize_tool_call_keeps_subject():
    assert ctx.summarize_tool_call("write_file", {"path": "src/a.py"}) == "write_file(src/a.py)"
    assert ctx.summarize_tool_call("run_tests", {}) == "run_tests()"


def test_summarize_result_takes_first_line():
    """多数工具输出第一行就是结论，后面是细节。"""
    out = ctx.summarize_tool_result("已写入 src/a.py（29 字符）\n其余细节…")
    assert "已写入" in out
    assert "其余细节" not in out


def test_summarize_empty_result_is_explicit():
    assert ctx.summarize_tool_result("") == "（无输出）"


def test_compact_keeps_information():
    """压缩后必须还能看出"写过哪个文件" —— 这是不重复劳动的关键。"""
    # 用真实长度的消息：工具返回往往几百字，压缩才有意义。
    # 内容太短时压缩无收益（加了序号反而更长），会正确地跳过压缩。
    messages = [
        {"role": "system", "content": "你是执行者"},
        {"role": "assistant", "content": "分析：" + "这段话很长" * 40, "tool_calls": [
            {"id": "1", "type": "function",
             "function": {"name": "write_file",
                          "arguments": json.dumps({"path": "src/a.py"})}}]},
        {"role": "tool", "content": "已写入 src/a.py（29 字符）\n" + "细节" * 200},
    ]
    compacted, dropped = ctx.compact_history(messages, keep_recent=0)
    assert dropped >= 1
    text = " ".join(m.get("content", "") for m in compacted)
    assert "src/a.py" in text, "压缩后丢了关键信息"
    assert "write_file" in text


def test_compact_preserves_system_rules():
    """system 是规则，压缩时整段保留 —— 重写会丢约束。"""
    messages = [
        {"role": "system", "content": "硬约束：不得放宽断言"},
        {"role": "user", "content": "做任务"},
        {"role": "assistant", "content": "好"},
    ]
    compacted, _ = ctx.compact_history(messages, keep_recent=0)
    assert compacted[0]["content"] == "硬约束：不得放宽断言"


def test_compact_keeps_recent_intact():
    """最近几条不压缩 —— 模型正在依赖的细节不能压。"""
    messages = [{"role": "system", "content": "sys"}]
    for i in range(10):
        messages.append({"role": "user", "content": f"第 {i} 条"})
    compacted, _ = ctx.compact_history(messages, keep_recent=3)
    assert compacted[-1]["content"] == "第 9 条"
    assert compacted[-3]["content"] == "第 7 条"


def test_compact_shrinks_significantly():
    """压缩必须真的变短，否则没有意义。"""
    messages = [{"role": "system", "content": "sys"}]
    for i in range(30):
        messages += [
            {"role": "assistant", "content": "我来分析一下这个问题" * 20},
            {"role": "tool", "content": "输出结果" * 50},
        ]
    before = ctx.estimate_chars(messages)
    compacted, _ = ctx.compact_history(messages, keep_recent=4)
    after = ctx.estimate_chars(compacted)
    assert after < before * 0.5, f"压缩效果不足: {before} → {after}"


def test_compact_noop_when_short():
    messages = [{"role": "system", "content": "a"}, {"role": "user", "content": "b"}]
    compacted, dropped = ctx.compact_history(messages, keep_recent=6)
    assert dropped == 0
    assert compacted is messages


def test_no_compaction_when_no_gain():
    """内容本来就很短时压缩反而更长 —— 必须跳过，不能做负优化。"""
    messages = [{"role": "system", "content": "sys"}]
    for i in range(6):
        messages += [{"role": "user", "content": "短"},
                     {"role": "assistant", "content": "短"}]
    compacted, dropped = ctx.compact_history(messages, keep_recent=0)
    assert dropped == 0, "无收益时不该压缩"


def test_estimate_chars_counts_tool_arguments():
    """估算必须把 tool_calls 的参数算进去，否则会低估。"""
    messages = [{"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "write_file", "arguments": '{"path": "x"}'}}]}]
    assert ctx.estimate_chars(messages) > 0


# ==================== 2. MoE：按角色激活 ====================

def test_lesson_kinds_differ_per_role():
    """不同角色关心不同经验 —— 这就是稀疏激活。"""
    assert ctx.ROLE_LESSON_KINDS["Coder"] != ctx.ROLE_LESSON_KINDS["Reviewer"]
    assert ctx.ROLE_LESSON_KINDS["single"] == ()   # 单 Agent 不筛选


def test_event_lessons_do_not_enter_prompt(tmp_path):
    """CHG-17：止损流水只做统计，不进 prompt —— 进了就是每轮重发同一句口号。"""
    loop = build_loop(tmp_path)
    from src.harness.lessons import Lesson

    loop.lessons.append(Lesson(kind="tool_error", trigger="工具报错",
                               rule="先确认路径", evidence="y"))
    text = ctx.lessons_for_role(loop.lessons, "Coder")
    assert "先确认路径" not in text
    assert loop.lessons.events()          # 事件层仍在，只是不进 prompt


def test_rules_enter_prompt_and_are_capped(tmp_path):
    """规则层进 prompt，但最多 3 条 / 400 字。"""
    loop = build_loop(tmp_path)
    loop.lessons.add_rule("先确认路径再写文件")
    text = ctx.lessons_for_role(loop.lessons, "Coder")
    assert "先确认路径再写文件" in text
    assert len(text) <= 400


def test_lessons_capped_in_length(tmp_path):
    """经验库会越积越多，不能让它反过来撑爆上下文。"""
    loop = build_loop(tmp_path)
    from src.harness.lessons import Lesson

    for i in range(60):
        loop.lessons.append(Lesson(kind="tool_error", trigger=f"问题{i}",
                                   rule="规则" * 30, evidence="e"))
    assert len(ctx.lessons_for_role(loop.lessons, "Coder")) <= 400


def test_empty_lessons_still_has_strong_rules(tmp_path):
    """没有历史经验时，强规则仍然常驻（禁 assert True / 局部修改）。"""
    loop = build_loop(tmp_path)
    text = ctx.lessons_for_role(loop.lessons, "Coder")
    assert "assert True" in text
    assert "apply_patch" in text


# ==================== 3. RL：失败自动沉淀 ====================

def test_abort_records_lesson_with_actionable_rule(tmp_path, monkeypatch):
    """撞上限也要沉淀 —— 以前只在 done/verify_failed 写，等于只在成功时学习。"""
    loop = build_loop(tmp_path)
    task = Task("T-1", "写个计算器", acceptance=acceptance())
    loop.tasks.add(task)
    loop._verify = lambda t, workspace=None: (True, "ok")

    monkeypatch.setattr("src.core.llm.chat", lambda **kw: ChatResult(
        content="", prompt_tokens=1, completion_tokens=1, total_tokens=2,
        model="test",
        tool_calls=[{"id": "c", "name": "list_files", "arguments": "{}"}]))

    loop.run_next()
    lessons = loop.lessons.all()
    assert lessons, "撞了 step_limit 却没沉淀任何经验"
    # 规则必须是可执行的动作，不是"又失败了"
    assert any("下次" in item.rule for item in lessons)


def test_lesson_rules_are_actionable():
    """每条规则都要给出动作。只描述现象的等于日志，不是策略。"""
    rules = [
        "下次把任务拆小，或先只读不改地摸清代码再动手",
        "下次减少单轮工具步数：先规划再连续执行，不要逐步试探",
        "下次先确认网络与 Key 再开工",
    ]
    for rule in rules:
        assert rule.startswith("下次"), f"规则未给出动作: {rule}"


def test_lessons_are_read_back_next_round(tmp_path, monkeypatch):
    """人工注入的规则下一轮必须真的进 prompt —— 否则等于没学。"""
    loop = build_loop(tmp_path)

    loop.lessons.add_rule("先确认路径越界再写文件", trigger="路径越界")
    task = Task("T-1", "x", acceptance=acceptance())
    prompt = loop._system_prompt(task, "Coder")
    assert "先确认路径越界再写文件" in prompt


# ==================== 4. 集成 ====================

def test_loop_compacts_when_over_limit(tmp_path, monkeypatch):
    """超限才压缩 —— 没超限就压缩等于白白丢细节。"""
    loop = build_loop(tmp_path)
    loop.cfg["context"]["max_context_chars"] = 100      # 很小的阈值
    long = [{"role": "system", "content": "sys"}]
    for i in range(8):
        # 长内容才反映真实场景：短内容压缩无收益，不会被压缩
        long += [{"role": "user", "content": "x" * 400},
                 {"role": "assistant", "content": "y" * 400}]
    result = loop._compact(long)
    assert ctx.estimate_chars(result) < ctx.estimate_chars(long) * 0.6


def test_no_compaction_below_limit(tmp_path):
    loop = build_loop(tmp_path)
    loop.cfg["context"]["max_context_chars"] = 10_000_000
    short = [{"role": "system", "content": "a"}, {"role": "user", "content": "b"}]
    assert loop._compact(short) is short
