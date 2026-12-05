"""沙箱：路径白名单 + 资源上限 + 命令执行。

安全边界的物理基础：模型只产生 JSON 指令，真正碰文件系统的是这里。

平台支持（三档，见 CommandResult.backend）：
    Linux / macOS —— rlimit：resource rlimit（CPU/内存/进程数/文件大小）+ os.setsid
    Windows       —— job：Job Object（CPU 时间/内存/活跃进程数），ctypes 零依赖
                     失败时自动降到 timeout-only
    timeout-only  —— 兜底：仅超时 + 输出截断

降级原则：**不假装生效**。降级时 limits_enforced=False 且 degraded_note 给出说明，
调用方据此提示用户，而不是默默少一层防护。

注意 resource 必须包一层 try：顶层直接 import 会让 Windows 在导入阶段就
ModuleNotFoundError，导致平台闸门根本没机会跑，报错变成看不懂的堆栈。
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import runtime, winjob

try:
    import resource
except ImportError:      # Windows 下不存在；由 check_platform() 统一拦截
    resource = None  # type: ignore[assignment]

IS_WINDOWS = sys.platform == "win32"
IS_UNIX = sys.platform in ("linux", "darwin")


class SandboxError(RuntimeError):
    """沙箱拒绝执行：路径越界或平台不支持。"""


@dataclass
class CommandResult:
    """命令执行结果。timeout 与 killed 分开表示，便于上层区分语义。

    backend 说明用的是哪套限制机制：
        "rlimit"       Unix：CPU / 内存 / 进程数 / 文件大小 全部生效
        "job"          Windows：Job Object 生效（CPU 时间 / 内存 / 进程数）
        "timeout-only" 降级：只保证超时与输出截断

    limits_enforced = (backend != "timeout-only") —— 降级必须可见，不能假装生效。
    """
    returncode: int
    stdout: str
    stderr: str
    timeout: bool = False
    truncated: bool = False
    backend: str = "rlimit"

    @property
    def limits_enforced(self) -> bool:
        return self.backend != "timeout-only"

    @property
    def degraded_note(self) -> str:
        """降级说明；未降级时为空串。"""
        if self.limits_enforced:
            return ""
        return ("（降级运行：仅强制超时与输出截断，CPU / 内存 / 进程数上限未生效。"
                "Windows 上通常需要 Windows 10 1607+ 才支持嵌套 Job Object。）")


def check_platform() -> None:
    """平台闸门：Windows 允许降级运行，其它平台直接拒绝。

    为什么不只放行 Unix：Windows 是主流环境，拒掉等于项目不可用。
    但降级必须可见（见 CommandResult.limits_enforced），不能假装限制生效。

    真正不支持的是 resource 不可用**且**不是 Windows 的情况（如某些精简 Unix）。
    """
    if IS_UNIX and resource is None:
        raise SandboxError("resource 模块不可用，无法设置资源上限。")
    if not IS_UNIX and not IS_WINDOWS:
        raise SandboxError(
            f"不支持的平台: {sys.platform}。目前支持 Windows（降级）、Linux / macOS（完整）。"
        )


def limits_available() -> bool:
    """资源上限是否可用。调用方据此判断是否要向用户说明降级。"""
    return IS_UNIX and resource is not None


def resolve_path(base: Path, target: str) -> Path:
    """把相对/含 ../ 的路径解析到 base 内；越界直接抛错，不做静默截断。"""
    base_real = Path(os.path.realpath(base))
    candidate = Path(os.path.realpath(base_real / target))
    if candidate != base_real and base_real not in candidate.parents:
        raise SandboxError(f"路径越界（可能被 ../ 穿越）: {target} -> {candidate}")
    return candidate


def is_sensitive(rel_path: str) -> bool:
    """敏感文件名单：工具层硬拦截读取，不靠 prompt 自觉。"""
    name = Path(rel_path).name
    patterns = (".env", ".key_store", "id_rsa", "id_ed25519", ".npmrc", ".pypirc")
    return name.startswith(".env") or name in patterns or name.endswith(".pem")


def _apply_limits(cpu_seconds: int, memory_mb: int, max_processes: int) -> None:
    """子进程 preexec 回调：设置 CPU / 内存 / 进程数上限。"""
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    resource.setrlimit(resource.RLIMIT_AS, (memory_mb * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_NPROC, (max_processes, max_processes))
    resource.setrlimit(resource.RLIMIT_FSIZE, (200 * 1024 * 1024,) * 2)
    os.setsid()  # 脱离会话，防止子进程组逃逸


def _finalize(stdout: str, stderr: str, code: int, timed_out: bool,
              max_output_chars: int, backend: str) -> CommandResult:
    """统一的收尾：截断 + 打包结果。三个分支共用，避免各写一遍。"""
    truncated = len(stdout) + len(stderr) > max_output_chars
    if truncated:
        stdout = stdout[:max_output_chars]
        stderr = stderr[:max_output_chars]
    return CommandResult(code, stdout, stderr, timed_out, truncated, backend)


_ENV_KEEP = {
    # Windows 必需
    "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
    "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
    # Unix / 通用
    "PATH", "HOME", "LANG", "LANGUAGE", "TERM", "TMPDIR", "USER", "LOGNAME",
    "SHELL", "PYTHONPATH", "PYTHONIOENCODING", "PYTHONUTF8",
}
_ENV_SECRET_MARKERS = (
    "KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "AUTH", "COOKIE",
    "CREDENTIAL", "PRIVATE", "DEEPSEEK", "OPENAI", "ANTHROPIC", "API_",
)
_ENV_SAFE_PREFIXES = ("LC_", "XDG_", "PYTHON")


def _is_secret_env(name: str) -> bool:
    upper = name.upper()
    return any(marker in upper for marker in _ENV_SECRET_MARKERS)


def _safe_env(extra: dict[str, str] | None) -> dict[str, str]:
    """构造子进程环境：只保留运行所需变量，剥离凭据。

    `extra` 来自验收命令的 `ENV=value` 前缀，属于模型可控输入；
    其中形似密钥/令牌的变量同样丢弃，避免“用环境变量前缀绕过清洗”。
    这不是完整的 OS 沙箱，但能挡住最容易发生的一类泄漏：
    模型写的测试代码直接读 `os.environ["DEEPSEEK_API_KEY"]`。
    """
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper in _ENV_KEEP or upper.startswith(_ENV_SAFE_PREFIXES):
            if not _is_secret_env(upper):
                env[key] = value
    if extra:
        for key, value in extra.items():
            upper = str(key).upper()
            if _is_secret_env(upper):
                continue
            env[str(key)] = str(value)
    return env


def _merge_env(extra: dict[str, str] | None) -> dict[str, str]:
    """兼容旧调用名；实际执行的是清洗后的环境构造。

    必须是"可运行环境 + 显式附加"，而不是直接继承父进程：
    `SDL_VIDEODRIVER=dummy python ...` 仍然可用，但 API Key 不进入子进程。
    """
    return _safe_env(extra)



def _run_unix(cmd: list[str], cwd: Path, cpu_seconds: int, memory_mb: int,
              max_processes: int, timeout: int, max_output_chars: int,
              env: dict[str, str] | None = None) -> CommandResult:
    """Unix 分支：rlimit 全生效 + setsid 脱离会话。"""
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout,
            env=_merge_env(env),
            preexec_fn=lambda: _apply_limits(cpu_seconds, memory_mb, max_processes),
        )
        stdout, stderr, code, timed_out = proc.stdout, proc.stderr, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
        code, timed_out = -1, True
    except FileNotFoundError as exc:
        raise SandboxError(f"命令不存在: {cmd[0]}") from exc
    return _finalize(stdout, stderr, code, timed_out, max_output_chars, "rlimit")


def _run_windows_job(cmd: list[str], cwd: Path, cpu_seconds: int, memory_mb: int,
                     max_processes: int, timeout: int, max_output_chars: int,
                     env: dict[str, str] | None = None) -> CommandResult | None:
    """Windows 分支：Job Object 生效。返回 None 表示 Job 不可用，调用方降级。"""
    handle = winjob.create_job(cpu_seconds, memory_mb, max_processes)
    if handle is None:
        return None

    try:
        proc = subprocess.Popen(
            cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, creationflags=winjob.creation_flags(), env=_merge_env(env),
        )
    except FileNotFoundError as exc:
        winjob.close_job(handle)
        raise SandboxError(f"命令不存在: {cmd[0]}") from exc

    # 立刻分配进 Job。不用 CREATE_SUSPENDED：Popen 拿不到主线程句柄，
    # 无法安全 ResumeThread；这里接受"分配前有几毫秒窗口"的代价。
    assigned = winjob.assign_process(handle, int(getattr(proc, "_handle", 0) or 0))

    try:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
            code, timed_out = proc.returncode, False
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
            code, timed_out = -1, True
    finally:
        winjob.close_job(handle)   # 设置了 KILL_ON_JOB_CLOSE，进程树随之清理

    backend = "job" if assigned else "timeout-only"
    return _finalize(stdout or "", stderr or "", code, timed_out,
                     max_output_chars, backend)


def _run_plain(cmd: list[str], cwd: Path, timeout: int, max_output_chars: int,
               env: dict[str, str] | None = None) -> CommandResult:
    """降级分支：只保证超时与输出截断。"""
    flags = winjob.creation_flags() if IS_WINDOWS else 0
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout, creationflags=flags,
                              env=_merge_env(env))
        stdout, stderr, code, timed_out = proc.stdout, proc.stderr, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
        code, timed_out = -1, True
    except FileNotFoundError as exc:
        raise SandboxError(f"命令不存在: {cmd[0]}") from exc
    return _finalize(stdout, stderr, code, timed_out, max_output_chars, "timeout-only")


def _with_pythonpath(cwd: Path, env: dict[str, str] | None) -> dict[str, str]:
    """生成项目常用 src 布局：把 cwd 与 cwd/src 放进 PYTHONPATH。

    验收命令常写 `from snake.game import ...`，而模型把包放在 `src/snake/`；
    不补这一层，命令从任务根一跑就 ModuleNotFoundError，自纠错会一直空转。
    """
    base = dict(env or {})
    paths = [str(cwd)]
    src = Path(cwd) / "src"
    if src.is_dir():
        paths.insert(0, str(src))
    old = base.get("PYTHONPATH") or os.environ.get("PYTHONPATH", "")
    if old:
        paths.append(old)
    base["PYTHONPATH"] = os.pathsep.join(paths)
    return base


def _normalize_python_command(cmd: list[str]) -> list[str]:
    """统一 python/python3/pytest 到当前解释器，避免 Windows 上假失败。"""
    if not cmd:
        return cmd
    head = str(cmd[0]).lower()
    if head in ("python", "python3", "py"):
        exe = (sys.executable if not getattr(sys, "frozen", False)
               else (runtime.python_executable() or sys.executable))
        return [exe] + list(cmd[1:])
    if head == "pytest":
        exe = (sys.executable if not getattr(sys, "frozen", False)
               else (runtime.python_executable() or sys.executable))
        return [exe, "-m", "pytest"] + list(cmd[1:])
    return cmd


def run_command(
    cmd: list[str],
    cwd: Path,
    cpu_seconds: int = 30,
    memory_mb: int = 512,
    max_processes: int = 64,
    timeout: int = 30,
    max_output_chars: int = 20000,
    env: dict[str, str] | None = None,
) -> CommandResult:
    """在受限的子进程中执行命令。超出输出上限时截断并标记。

    三档能力，用 CommandResult.backend 标明实际生效的那一档：
        rlimit       —— Linux/macOS：CPU / 内存 / 进程数 / 文件大小 全生效
        job          —— Windows：Job Object 生效（CPU 时间 / 内存 / 进程数）
        timeout-only —— 降级：仅超时与输出截断

    env 是**追加**到当前进程环境上的变量，不是替换；用于
    `SDL_VIDEODRIVER=dummy python ...` 这类带环境变量前缀的验收命令。

    打包成 exe 后没有随包的 Python 给子进程用：这里把 `python` 换成
    本机真实解释器（项目 .venv → PATH → py 启动器）。找不到就给出
    能照着做的错误，而不是让模型看到"命令不存在: python"反复改代码。
    """
    env = _with_pythonpath(Path(cwd), env)
    cmd = _normalize_python_command(list(cmd))
    check_platform()

    cmd = list(cmd)
    if cmd and runtime.is_frozen():
        try:
            cmd = runtime.translate_python(cmd, project=Path(cwd))
        except RuntimeError as exc:
            raise SandboxError(str(exc)) from exc

    if limits_available():
        return _run_unix(cmd, cwd, cpu_seconds, memory_mb,
                         max_processes, timeout, max_output_chars, env)

    if IS_WINDOWS:
        result = _run_windows_job(cmd, cwd, cpu_seconds, memory_mb,
                                  max_processes, timeout, max_output_chars, env)
        if result is not None:
            return result

    return _run_plain(cmd, cwd, timeout, max_output_chars, env)
