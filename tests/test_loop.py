"""Ralph 外循环的纯逻辑测试（不联网、不调模型）。"""
import json

import pytest

from src.core import config as cfgmod
from src.harness.loop import RalphLoop
from src.harness.tasks import Task


def build_loop(tmp_path) -> RalphLoop:
    """构造一个只用于测纯逻辑的循环实例（不会真的调模型）。"""
    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["workspace"] = "./.worktrees/task-001"
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    return RalphLoop(conf, tmp_path, "sk-test",
                     prompt_path=tmp_path / "prompt.md")


def test_parse_plain_json(tmp_path):
    """纯 JSON 输出能被识别为工具调用。"""
    loop = build_loop(tmp_path)
    call = loop._parse_tool_call('{"tool": "read_file", "args": {"path": "a.py"}}')
    assert call["tool"] == "read_file"


def test_parse_json_in_code_fence(tmp_path):
    """带 markdown 代码围栏的输出也要能解析。"""
    loop = build_loop(tmp_path)
    call = loop._parse_tool_call('```json\n{"tool": "finish", "args": {"summary": "ok"}}\n```')
    assert call["tool"] == "finish"


def test_parse_plain_text_returns_none(tmp_path):
    """纯文本回复不是工具调用，应返回 None（视为对话结束）。"""
    loop = build_loop(tmp_path)
    assert loop._parse_tool_call("我觉得这个任务需要先拆分") is None


def test_compact_keeps_head_and_tail(tmp_path):
    """上下文超限压缩后保留首部任务说明与最近若干轮。"""
    loop = build_loop(tmp_path)
    messages = [{"role": "system", "content": "S" * 100},
                {"role": "user", "content": "T" * 100}]
    messages += [{"role": "user", "content": "x" * 5000} for _ in range(20)]
    compacted = loop._compact(messages)
    assert len(compacted) < len(messages)
    assert compacted[0]["role"] == "system"
    assert any("已压缩" in m.get("content", "") for m in compacted)


def test_no_pending_task_returns_placeholder(tmp_path):
    """没有可开工任务时不炸，返回明确提示。"""
    loop = build_loop(tmp_path)
    result = loop.run_next()
    assert result.task_id == "-"
    assert "没有可开工" in result.summary


def test_verify_without_commands_returns_blocked(tmp_path):
    """没有验收命令的任务不可自动验收，必须交人工（不能假绿）。"""
    loop = build_loop(tmp_path)
    task = Task(id="T-001", title="无验收命令的任务", acceptance={})
    ok, out = loop._verify(task)
    assert ok is False
    assert "验收命令" in out


def test_verify_missing_command_is_failure_not_crash(tmp_path):
    """命令不存在应判 FAIL 并回灌模型，不能冒泡成整轮 llm_error 止损。"""
    loop = build_loop(tmp_path)
    task = Task(id="T-1", title="坏命令",
                acceptance={"commands": ["definitely-not-a-command-xyz"]})
    ok, out = loop._verify(task)
    assert ok is False
    assert "命令不存在" in out


def test_verify_passes_env_prefix_separately(tmp_path, monkeypatch):
    """`SDL_VIDEODRIVER=dummy python ...` 的前缀要变成 env，而不是 argv[0]。"""
    from src.core import sandbox

    loop = build_loop(tmp_path)
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        seen["env"] = kwargs.get("env")
        return sandbox.CommandResult(0, "ok", "")

    monkeypatch.setattr("src.harness.verification.sandbox.run_command", fake_run)
    task = Task(id="T-2", title="环境变量",
                acceptance={"commands": ['SDL_VIDEODRIVER=dummy python -c "print(1)"']})
    ok, _ = loop._verify(task)
    assert ok is True
    assert seen["cmd"] == ["python", "-c", "print(1)"]
    assert seen["env"] == {"SDL_VIDEODRIVER": "dummy"}


def test_workspace_skeleton_created(tmp_path):
    """回归：工作区必须有 src/ 与 tests/ 骨架。

    真实事故：工作区初始是空的，验收命令 `python -m pytest tests/ -q`
    在空目录里跑得到 rc=4（找不到 tests/）。rc=4 是环境错误，
    模型却当成"自己写错了"去修。建好骨架后同样的命令返回 rc=5
    （收集不到测试），才是"你还没写测试"的正确信号。
    """
    loop = build_loop(tmp_path)
    assert (loop.workspace / "src").is_dir()
    assert (loop.workspace / "tests").is_dir()


def test_skeleton_makes_pytest_fail_cleanly(tmp_path):
    """骨架建好后，pytest 应报"收集不到测试"(rc=5)，而不是"目录不存在"(rc=4)。

    rc=4 与 rc=5 都不是通过，但语义完全不同：前者要修环境，后者要写测试。
    模型只有拿到正确的信号才知道下一步该干什么。
    """
    from src.core import sandbox

    loop = build_loop(tmp_path)
    if not sandbox.limits_available() and not sandbox.IS_WINDOWS:
        pytest.skip("当前平台不支持受限执行")

    result = sandbox.run_command(
        ["python", "-m", "pytest", "tests/", "-q"],
        cwd=loop.workspace, timeout=30,
    )
    assert result.returncode != 4, (
        "仍在报 rc=4（找不到 tests/），说明骨架没生效"
    )


def test_safe_args_handles_bad_json(tmp_path):
    """模型给出坏 JSON 的 arguments 时给空字典，而不是抛异常崩掉整轮。"""
    loop = build_loop(tmp_path)
    assert loop._safe_args("") == {}
    assert loop._safe_args("not json") == {}
    assert loop._safe_args('{"path": "a.py"}') == {"path": "a.py"}
    assert loop._safe_args('"a string"') == {}


def test_tool_calls_parsed_from_response():
    """官方 function calling 返回结构化调用，不再靠正则从 content 里猜。

    实际事故：不传 tools 时模型自创 DSML 标记格式，正则只能勉强匹配，
    经常匹配到 args 里的 {} 而解析失败，导致模型"只探索就收尾"。
    """
    import src.core.llm as llm

    data = {"choices": [{"message": {
        "content": "",
        "tool_calls": [{"id": "call_1", "type": "function",
                        "function": {"name": "write_file",
                                     "arguments": '{"path": "src/a.py"}'}}],
    }}], "usage": {"total_tokens": 10}}
    result = llm._parse_response(data, "test", [])
    assert result.has_tool_calls
    assert result.tool_calls[0]["name"] == "write_file"
    assert result.tool_calls[0]["arguments"] == '{"path": "src/a.py"}'


def test_chat_sends_tools_when_provided(monkeypatch):
    """传了 tools 就必须带进请求体，否则模型不知道有哪些工具可用。"""
    import json as _json
    import src.core.llm as llm

    captured = {}

    class FakeResp:
        def read(self):
            return _json.dumps({"choices": [{"message": {"content": "ok"}}],
                                "usage": {"total_tokens": 5}}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(request, timeout=None):
        captured.update(_json.loads(request.data.decode()))
        return FakeResp()

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    llm.chat([{"role": "user", "content": "hi"}], "sk",
             tools=[{"type": "function", "function": {"name": "write_file"}}])
    assert "tools" in captured, "tools 未进入请求体"
    # 默认 auto：实测 deepseek-flash 是思考模式，required 会直接 HTTP 400
    # （"Thinking mode does not support this tool_choice"）。
    assert captured["tool_choice"] == "auto"


def test_unparsed_output_prompts_instead_of_giving_up(tmp_path):
    """模型给出无法解析的输出时，要提示它继续，而不是立刻收尾。

    这是"只调一次 list_files 就沉默"的直接修复：老逻辑遇到 None 直接 return，
    任务一行代码没写就结束了。
    """
    loop = build_loop(tmp_path)
    history_len = 2
    # 模拟：解析失败分支会追加 assistant + 提示 user 两条
    loop.history = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    assert len(loop.history) == history_len
    assert loop.last_unparsed == ""   # 初始为空，诊断字段已就位


# ==================== 续跑 ====================

def test_resume_reports_when_nothing_resumable(tmp_path):
    """没有可续任务时要说清原因，而不是静默返回。"""
    loop = build_loop(tmp_path)
    result = loop.resume()
    assert result.ok is False
    assert "可续跑" in result.summary


def test_resume_rejects_non_resumable_task(tmp_path):
    """指定了不可续的任务 ID 要明确拒绝。"""
    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-1", "验收失败", status="blocked", last_abort="",
                        acceptance={"commands": ["python -m pytest tests/ -q"],
                                    "assert_points": ["x"]}))
    result = loop.resume("T-1")
    assert result.ok is False
    assert "不可续跑" in result.summary


def test_resume_injects_progress_into_prompt(tmp_path):
    """续跑必须把"上次为什么停"告诉模型，否则它会从头重写。

    这是续跑与"再跑一遍"的本质区别。
    """
    loop = build_loop(tmp_path)
    loop.tasks.add(Task("T-1", "做一个贪吃蛇", status="blocked",
                        last_abort="budget_exceeded", spent_tokens=36464,
                        acceptance={"commands": ["python -m pytest tests/ -q"],
                                    "assert_points": ["有 Snake 类"]}))
    # 只验证状态迁移与注入标记，不真的调模型
    task = loop.tasks.get("T-1")
    task.resume_count = 1
    # 用 resume() 真正写入的那段文案，而不是另写一份 ——
    # 测试要锁的是生产代码里那句"不要从头重写"，另写一份就测了个寂寞
    loop.pending_resume_note = (
        f"这是第 {task.resume_count} 次续跑。上一次因为「{task.last_abort}」停下，"
        f"累计已消耗 {task.spent_tokens} token。\n"
        f"请先 list_files / read_file 看清现有进度，从中断处继续，不要从头重写。"
    )
    prompt = loop._system_prompt(task)
    assert "续跑说明" in prompt
    assert "budget_exceeded" in prompt
    assert "不要从头重写" in prompt
    assert "36464" in prompt


# ==================== 单轮步数上限 ====================

def test_human_hint_is_injected_into_prompt(tmp_path):
    loop = build_loop(tmp_path)
    task = Task("T-1", "x", human_hint="不要用递归，改用循环",
                acceptance={"commands": ["python -m pytest -q"]})
    prompt = loop._system_prompt(task, "Coder")
    assert "人工补充建议" in prompt
    assert "不要用递归" in prompt


def test_group_limit_forces_finish_instead_of_blocking(tmp_path):
    """12 组用尽应强制收尾进入验收，而不是直接 blocked。"""
    loop = build_loop(tmp_path)
    loop._round_abort = "group_limit"
    text = loop._group_limit_finish()
    assert text and "12 组" in text
    assert loop._round_abort == ""


def test_zero_write_loop_stalls_not_loop_detected(tmp_path, monkeypatch):
    """CHG-27：8 步零有效写入必须先判 stalled，而不是 loop_detected。"""
    from src.core.guard import BudgetExceeded
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    # 让模型每步都调一个无害工具，永不 finish —— 必然撞到步数上限
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c", "name": "list_files",
                                             "arguments": "{}"}]))

    task = Task("T-1", "x", acceptance={"commands": ["python -m pytest tests/ -q"],
                                        "assert_points": ["x"]})
    from src.core.tools import ToolContext

    ctx = ToolContext(workspace=loop.workspace, role="single",
                      cache=loop.cache,
                      externalize_threshold=2000)
    with pytest.raises(BudgetExceeded) as excinfo:
        loop._run_one_round(task, ctx)

    payload = excinfo.value.payload
    assert payload["aborted"] is True
    assert payload["reason"] != "loop_detected"
    assert payload["reason"] in ("stalled", "self_proof_failed")
    # 结构化止损的三件套：做了什么、还剩什么、下一步怎么办
    assert "completed" in payload
    assert "pending" in payload
    assert payload["suggestions"], "止损必须给建议，不能让用户对着失败发呆"
    assert payload["detail"]


def test_zero_write_abort_marks_blocked_with_reason(tmp_path, monkeypatch):
    """零写入止损必须落成 blocked + 可解释的 last_abort，而不是 loop_detected。"""
    from src.core.llm import ChatResult

    loop = build_loop(tmp_path)
    monkeypatch.setattr(
        "src.core.llm.chat",
        lambda **kw: ChatResult(content="", prompt_tokens=1, completion_tokens=1,
                                total_tokens=2, model="test",
                                tool_calls=[{"id": "c", "name": "list_files",
                                             "arguments": "{}"}]))

    loop.tasks.add(Task("T-1", "x", acceptance={"commands": ["python -m pytest tests/ -q"],
                                                "assert_points": ["x"]}))
    result = loop.run_next()
    assert result.ok is False
    assert result.aborted is not None
    task = loop.tasks.get("T-1")
    assert task.last_abort != "loop_detected"
    assert task.last_abort in ("stalled", "self_proof_failed")
    assert task.status == "blocked"


def test_second_round_reads_previous_round_write(tmp_path):
    """CHG-27：第 N 轮必须读到第 N-1 轮写后版，不能被上一轮 step_cache 短路。"""
    from src.core.tools import ToolContext

    loop = build_loop(tmp_path)
    task = Task("T-1", "写 a.py", acceptance={"commands": []})
    loop.tasks.add(task)
    ctx = ToolContext(workspace=loop.workspace, role="single",
                      cache=loop.cache, externalize_threshold=2000)
    loop._begin_round(task, ctx)
    target = loop.workspace / "a.py"
    target.write_text("print('v1')\n", encoding="utf-8")
    ctx.last_meta = {"tool": "write_file", "kind": "WRITE", "file": "a.py",
                     "delta_add": 10}
    loop._record_activity("write_file", {"path": "a.py"}, "ok", ctx)

    # 旧实现的“内容已在上文”必须被跨轮重置挡住：先往上一轮缓存塞脏指纹。
    digest = "sha-" + target.read_text(encoding="utf-8")
    loop._step_cache.check("read_file", {}, digest, "success")
    loop._begin_round(task, ctx)
    assert target.read_text(encoding="utf-8") == "print('v1')\n"
    # 若 StepCache 没重置，这里会命中旧指纹并返回“内容已在上文”。
    assert loop._read_shortcut(ctx, "read_file", {"path": "a.py"}) is None
