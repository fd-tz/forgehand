"""Windows Job Object 沙箱：用 ctypes 直接调 Win32 API，零第三方依赖。

为什么不用 pywin32：它是重量级依赖，在精简 Python / 部分 CI 上装不上，
一旦装不上整个沙箱就跟着不可用。ctypes 是标准库，代价是手写几个结构体，
换来的是"装上项目就能用"。

设计原则：**失败一律降级，绝不因沙箱而让主流程崩掉**。
Job 创建失败、进程分配失败（例如父进程已在 Job 里且系统不支持嵌套），
都返回 None / False，由 sandbox.run_command 落到"只保证超时与截断"的分支。

能力对照（Windows 上）：
    CPU 时间上限        —— PerProcessUserTimeLimit（100ns 单位）
    进程内存上限        —— ProcessMemoryLimit
    活跃进程数上限      —— ActiveProcessLimit
    进程随 Job 关闭而终止 —— KILL_ON_JOB_CLOSE（清理整个进程树）
"""
from __future__ import annotations

import ctypes
import sys

IS_WINDOWS = sys.platform == "win32"

# ---------- 常量：平台无关，便于测试与文档 ----------
CPU_TICKS_PER_SECOND = 10_000_000        # PerProcessUserTimeLimit 以 100ns 为单位

JobObjectExtendedLimitInformation = 9
JOB_OBJECT_LIMIT_PROCESS_TIME = 0x00000002
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK = 0x00001000

CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000            # 跑子进程时不弹控制台黑框


def job_limits(cpu_seconds: int, memory_mb: int, max_processes: int) -> dict:
    """计算 Job Object 的限制参数。

    纯计算、不碰 Win32 API —— 这样它能在任何平台上被测试，
    而不需要真的有一台 Windows。
    """
    return {
        "cpu_ticks": cpu_seconds * CPU_TICKS_PER_SECOND,
        "process_memory_bytes": memory_mb * 1024 * 1024,
        "active_process_limit": max_processes,
        "flags": (
            JOB_OBJECT_LIMIT_PROCESS_TIME
            | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            | JOB_OBJECT_LIMIT_PROCESS_MEMORY
            | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            | JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK
        ),
    }


def creation_flags() -> int:
    """子进程创建标志：独立进程组 + 不弹窗口。"""
    return CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW


if IS_WINDOWS:
    import ctypes.wintypes as wt

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        """JOBOBJECT_BASIC_LIMIT_INFORMATION（64 位下 sizeof = 64）。"""

        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wt.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wt.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wt.DWORD),
            ("SchedulingClass", wt.DWORD),
        ]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    def _kernel32():
        return ctypes.WinDLL("kernel32", use_last_error=True)

    def struct_size() -> int:
        """结构体大小，供自检用（写错会导致 SetInformationJobObject 失败）。"""
        return ctypes.sizeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION)

    def create_job(cpu_seconds: int, memory_mb: int, max_processes: int):
        """创建并配置 Job Object。失败返回 None（调用方降级）。"""
        try:
            k32 = _kernel32()
            k32.CreateJobObjectW.restype = wt.HANDLE
            k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
            handle = k32.CreateJobObjectW(None, None)
            if not handle:
                return None

            limits = job_limits(cpu_seconds, memory_mb, max_processes)
            info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.PerProcessUserTimeLimit = limits["cpu_ticks"]
            info.BasicLimitInformation.ActiveProcessLimit = limits["active_process_limit"]
            info.BasicLimitInformation.LimitFlags = limits["flags"]
            info.ProcessMemoryLimit = limits["process_memory_bytes"]

            k32.SetInformationJobObject.argtypes = [
                wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
            ok = k32.SetInformationJobObject(
                handle, JobObjectExtendedLimitInformation,
                ctypes.byref(info), ctypes.sizeof(info))
            if not ok:
                k32.CloseHandle(handle)
                return None
            return handle
        except Exception:
            return None      # 沙箱不该让主流程崩掉

    def assign_process(handle, process_handle: int) -> bool:
        """把进程加入 Job。父进程已在 Job 且系统不支持嵌套时会失败 → 降级。"""
        try:
            k32 = _kernel32()
            k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
            return bool(k32.AssignProcessToJobObject(handle, wt.HANDLE(process_handle)))
        except Exception:
            return False

    def close_job(handle) -> None:
        """关闭 Job 句柄；因设置了 KILL_ON_JOB_CLOSE，进程树会随之终止。"""
        try:
            _kernel32().CloseHandle(handle)
        except Exception:
            pass

    def available() -> bool:
        """Job Object 在当前进程是否可用（Windows 上试创建一次才知道）。"""
        probe = create_job(30, 512, 64)
        if probe is None:
            return False
        close_job(probe)
        return True

else:  # 非 Windows：同名空实现，保证 import 不失败
    def struct_size() -> int:
        return 0

    def create_job(cpu_seconds: int, memory_mb: int, max_processes: int):
        return None

    def assign_process(handle, process_handle: int) -> bool:
        return False

    def close_job(handle) -> None:
        return None

    def available() -> bool:
        return False
