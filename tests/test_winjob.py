"""Windows Job Object 沙箱测试。

分两类：
    1. 纯计算（job_limits / creation_flags）—— 任何平台都能跑，不碰 Win32 API
    2. 真机验证（skipif 非 Windows）—— 只有 Windows 上才执行，验证限制真的生效

沙盒是 Linux，第 2 类只能在用户 Windows 机器上跑。这里写好并放进来，
用户在 Windows 上跑 pytest 时它们会自动执行。
"""
import sys

import pytest

from src.core import winjob


# ---------- 纯计算：三平台都能跑 ----------

def test_cpu_ticks_conversion():
    """CPU 秒必须换算成 100ns 单位 —— 差一个数量级就会限错。"""
    limits = winjob.job_limits(cpu_seconds=30, memory_mb=512, max_processes=64)
    assert limits["cpu_ticks"] == 30 * 10_000_000
    assert limits["cpu_ticks"] == 300_000_000


def test_memory_converted_to_bytes():
    limits = winjob.job_limits(cpu_seconds=30, memory_mb=512, max_processes=64)
    assert limits["process_memory_bytes"] == 512 * 1024 * 1024


def test_process_limit_passthrough():
    limits = winjob.job_limits(cpu_seconds=30, memory_mb=512, max_processes=8)
    assert limits["active_process_limit"] == 8


def test_flags_include_all_limits():
    """四类限制都要置位，少一个就少一层防护。"""
    flags = winjob.job_limits(30, 512, 64)["flags"]
    assert flags & winjob.JOB_OBJECT_LIMIT_PROCESS_TIME
    assert flags & winjob.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
    assert flags & winjob.JOB_OBJECT_LIMIT_PROCESS_MEMORY
    assert flags & winjob.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE


def test_flags_include_breakaway_for_nested_jobs():
    """父进程可能已在 Job 里（如某些 CI），没有 breakaway 就无法分配。"""
    flags = winjob.job_limits(30, 512, 64)["flags"]
    assert flags & winjob.JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK


def test_creation_flags_no_window():
    """跑子进程不能弹控制台黑框。"""
    flags = winjob.creation_flags()
    assert flags & winjob.CREATE_NO_WINDOW
    assert flags & winjob.CREATE_NEW_PROCESS_GROUP


def test_available_reflects_platform():
    """非 Windows 上必须明确不可用，不能假装支持。"""
    if sys.platform == "win32":
        assert winjob.available() in (True, False)   # 取决于系统是否支持嵌套 Job
    else:
        assert winjob.available() is False


def test_create_job_returns_none_off_windows():
    """非 Windows 上 create_job 返回 None，交由调用方降级。"""
    if sys.platform != "win32":
        assert winjob.create_job(30, 512, 64) is None
        assert winjob.assign_process(None, 0) is False


# ---------- 真机验证：仅 Windows ----------

pytestmark_win = pytest.mark.skipif(
    sys.platform != "win32", reason="仅在 Windows 上验证 Job Object 真实行为"
)


@pytestmark_win
def test_job_can_be_created_and_closed():
    """Job 能创建、能关闭，句柄不为 None。"""
    handle = winjob.create_job(cpu_seconds=30, memory_mb=512, max_processes=8)
    assert handle is not None, "Job 创建失败，可能系统不支持嵌套 Job"
    winjob.close_job(handle)


@pytestmark_win
def test_struct_size_is_reasonable():
    """结构体大小自检：64 位 Windows 上应为 144 字节左右。

    sizeof 写错会让 SetInformationJobObject 静默失败 —— 那种失败最难查。
    """
    size = winjob.struct_size()
    assert size > 0
    assert size == 144, f"JOBOBJECT_EXTENDED_LIMIT_INFORMATION 大小异常: {size}"


@pytestmark_win
def test_memory_limit_actually_kills_child(tmp_path):
    """真的让它吃内存，验证上限生效（而不是只配置不生效）。"""
    from src.core import sandbox

    if not winjob.available():
        pytest.skip("Job Object 不可用，跳过真机内存限制验证")

    result = sandbox.run_command(
        [sys.executable, "-c", "x = bytearray(900 * 1024 * 1024)"],
        cwd=tmp_path,
        memory_mb=64,          # 远小于要分配的 900MB
        timeout=30,
    )
    # 超内存会被 Job 终止：要么非 0 退出，要么超时
    assert result.returncode != 0 or result.timeout, (
        "内存上限未生效：子进程吃下 900MB 却正常退出"
    )
