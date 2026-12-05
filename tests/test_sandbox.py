"""沙箱与工具层守卫的测试（平台自适应）。

前半部分是常规测试，后半部分是 4 个守卫的 smoke test（smoke_ 前缀）——
每个只验证"该过的能过、该拦的被拦"这两面，是改动守卫后最快的一道保险。

所有命令都走 tests/platform_cmd.py 构造，不写 echo / sleep：
那两个在 Windows 上不存在，直接写会让整批测试在 Windows 全红。
"""
import pytest

from src.core import sandbox, tools
from src.core.tools import ToolContext, ToolError
from platform_cmd import echo_cmd, sleep_cmd, huge_output_cmd


def smoke_ctx(tmp_path, role: str) -> ToolContext:
    """构造工具上下文。"""
    return ToolContext(workspace=tmp_path, role=role,
                       audit_path=tmp_path / "audit.jsonl")


def test_resolve_path_blocks_traversal(tmp_path):
    """../ 穿越必须被拒绝，且不做静默截断。"""
    with pytest.raises(sandbox.SandboxError, match="越界"):
        sandbox.resolve_path(tmp_path, "../outside.py")


def test_resolve_path_allows_inner(tmp_path):
    """工作区内的路径应正常解析。"""
    target = sandbox.resolve_path(tmp_path, "src/app.py")
    assert str(target).startswith(str(tmp_path.resolve()))


def test_sensitive_files_detected():
    """敏感文件名单命中即拦截。"""
    assert sandbox.is_sensitive(".env")
    assert sandbox.is_sensitive(".env.local")
    assert sandbox.is_sensitive("id_rsa")
    assert not sandbox.is_sensitive("src/main.py")


def test_run_command_basic(tmp_path):
    """正常命令能跑，返回码为 0。"""
    result = sandbox.run_command(echo_cmd("hello"), cwd=tmp_path,
                                 max_processes=512, timeout=10)
    assert result.returncode == 0
    assert "hello" in result.stdout


def test_run_command_timeout(tmp_path):
    """超时必须被终止，而不是无限等待。"""
    result = sandbox.run_command(sleep_cmd(5), cwd=tmp_path,
                                 max_processes=512, timeout=1)
    assert result.timeout is True
    assert result.returncode == -1


def test_run_command_truncates_huge_output(tmp_path):
    """超长输出必须截断并标记，避免把上下文撑爆。"""
    result = sandbox.run_command(huge_output_cmd(50000), cwd=tmp_path,
                                 max_processes=512, timeout=20,
                                 max_output_chars=1000)
    assert result.truncated is True
    assert len(result.stdout) <= 1000


def test_run_command_accepts_extra_env(tmp_path):
    """环境变量前缀必须真正传给子进程，而不是被当成命令名。"""
    import sys

    code = ("import os, sys; "
            "sys.stdout.write(os.environ.get('AGENT_FORGE_ENV_PROBE', 'missing'))")
    result = sandbox.run_command(
        [sys.executable, "-c", code], cwd=tmp_path,
        max_processes=512, timeout=10,
        env={"AGENT_FORGE_ENV_PROBE": "dummy"},
    )
    assert result.returncode == 0
    assert result.stdout.strip() == "dummy"


def test_delete_file_tool_removes_only_files(tmp_path):
    """v1.3 R4：给模型一个真正的删除动作，别再写空内容假装删除。"""
    ctx = smoke_ctx(tmp_path, "Coder")
    (tmp_path / "src").mkdir()
    target = tmp_path / "src" / "tmp.py"
    target.write_text("x", encoding="utf-8")
    assert "已删除" in tools.tool_delete_file(ctx, {"path": "src/tmp.py"})
    assert not target.exists()

    (tmp_path / "src" / "dir").mkdir()
    with pytest.raises(ToolError, match="只能删文件"):
        tools.tool_delete_file(ctx, {"path": "src/dir"})


def test_syntax_error_is_rejected_before_write(tmp_path):
    """CHG-32：语法错误的 .py 不落盘，避免再花一次模型往返。"""
    ctx = smoke_ctx(tmp_path, "Coder")
    with pytest.raises(ToolError, match="语法错误"):
        tools.execute_tool("write_file", {"path": "src/bad.py",
                                          "content": "def x(:\n"}, ctx)
    assert not (tmp_path / "src" / "bad.py").exists()


def test_missing_tool_argument_is_a_tool_error(tmp_path):
    """模型漏传 path 时回可读参数错误，不能把整轮打成 llm_error。"""
    ctx = smoke_ctx(tmp_path, "Coder")
    with pytest.raises(ToolError, match="工具参数错误"):
        tools.execute_tool("write_file", {}, ctx)


def test_missing_command_raises(tmp_path):
    """命令不存在时给出明确错误，而不是空输出。"""
    with pytest.raises(sandbox.SandboxError, match="命令不存在"):
        sandbox.run_command(["definitely-not-a-command-xyz"], cwd=tmp_path,
                            max_processes=512, timeout=10)


def test_limits_enforced_flag_matches_platform(tmp_path):
    """backend 必须是三档之一，且降级可见 —— 不假装生效。"""
    result = sandbox.run_command(echo_cmd("x"), cwd=tmp_path,
                                 max_processes=512, timeout=10)
    assert result.backend in ("rlimit", "job", "timeout-only")
    assert result.limits_enforced == (result.backend != "timeout-only")

    if sandbox.limits_available():          # Unix：必须是完整档
        assert result.backend == "rlimit"
        assert result.degraded_note == ""
    if result.backend == "timeout-only":    # 降级：必须给出说明
        assert "降级" in result.degraded_note


def test_windows_uses_job_when_available(tmp_path):
    """Windows 上若 Job 可用就应该用 job 档，而不是白白降级。"""
    if not sandbox.IS_WINDOWS:
        pytest.skip("仅 Windows 相关")
    from src.core import winjob

    result = sandbox.run_command(echo_cmd("x"), cwd=tmp_path, timeout=10)
    if winjob.available():
        assert result.backend == "job", "Job 可用却没用，白丢一层防护"
    else:
        assert result.backend == "timeout-only"


# ==================== 守卫 smoke test ====================
# 每个守卫只验证两面：该过的能过、该拦的被拦。
# 改动守卫后先跑这 4 条，比跑全量快得多。


def test_smoke_resolve_path(tmp_path):
    """守卫一：路径白名单 —— 合法路径通过，../ 越界抛 SandboxError。"""
    inner = sandbox.resolve_path(tmp_path, "src/app.py")
    assert str(inner).startswith(str(tmp_path.resolve()))

    with pytest.raises(sandbox.SandboxError, match="越界"):
        sandbox.resolve_path(tmp_path, "../outside.py")


def test_smoke_is_sensitive(tmp_path):
    """守卫二：敏感文件 —— .env 返回 True，普通文件返回 False。"""
    assert sandbox.is_sensitive(".env") is True
    assert sandbox.is_sensitive("normal.py") is False


def test_smoke_check_write_permission(tmp_path):
    """守卫三：写权限 —— Coder 写 src/ 通过，写 tests/ 抛 ToolError。"""
    ctx = smoke_ctx(tmp_path, "Coder")

    tools._check_write_permission(ctx, "src/app.py")   # 该过的能过

    with pytest.raises(ToolError, match="不能写|无权写入"):
        tools._check_write_permission(ctx, "tests/test_app.py")


def test_smoke_run_command(tmp_path):
    """守卫四：受限执行 —— 正常命令 rc=0，超时命令 timeout=True。"""
    ok = sandbox.run_command(echo_cmd("hi"), cwd=tmp_path,
                             max_processes=512, timeout=10)
    assert ok.returncode == 0 and "hi" in ok.stdout

    slow = sandbox.run_command(sleep_cmd(5), cwd=tmp_path,
                               max_processes=512, timeout=1)
    assert slow.timeout is True and slow.returncode == -1
