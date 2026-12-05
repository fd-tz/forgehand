"""程序内运行：跑当前文件 / 跑项目测试，把结果直接回给工作台。

为什么放在 harness 而不是 core/tools：
- 这是**人点按钮**发起的本地执行，不是 Agent 的工具调用，不占 12 组、
  不进模型上下文；和 `run_tests` 工具（验收命令）是两条路。
- 只允许项目内文件、固定超时、输出截断，避免一次误点把界面卡死。
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

MAX_OUTPUT = 20_000
RUN_TIMEOUT = 30
TEST_TIMEOUT = 180


def _python() -> str:
    from ..core import runtime

    exe = runtime.python_executable()
    if exe:
        return exe
    if not getattr(sys, "frozen", False):
        return sys.executable
    raise ValueError("找不到本机 Python：请在 config.runtime.python 指定")


def _run(args: list[str], cwd: Path, timeout: int) -> dict:
    started = time.time()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            args, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
            creationflags=flags,
        )
        code, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        code = -9
        out = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        err = f"超时（>{timeout}s），已终止"
    except OSError as exc:
        return {"ok": False, "code": -1, "stdout": "",
                "stderr": f"启动失败: {exc}", "seconds": 0.0}
    return {"ok": code == 0, "code": code,
            "stdout": (out or "")[-MAX_OUTPUT:],
            "stderr": (err or "")[-MAX_OUTPUT:],
            "seconds": round(time.time() - started, 2)}


def run_file(project: Path, rel: str, timeout: int = RUN_TIMEOUT) -> dict:
    """运行项目内的一个 Python 文件（在项目根下，30s 超时）。"""
    target = (Path(project) / rel).resolve()
    root = Path(project).resolve()
    if root not in target.parents and target != root:
        raise ValueError("只能运行项目内的文件")
    if not target.is_file():
        raise ValueError(f"文件不存在: {rel}")
    if target.suffix.lower() != ".py":
        raise ValueError("目前只支持直接运行 .py 文件（其它类型请用跑测试）")
    result = _run([_python(), str(target)], root, timeout)
    result["command"] = f"python {target.relative_to(root).as_posix()}"
    return result


def run_tests(project: Path, timeout: int = TEST_TIMEOUT) -> dict:
    """在项目根跑 `pytest -q`，输出截断到 20KB。"""
    result = _run([_python(), "-m", "pytest", "-q"], Path(project), timeout)
    result["command"] = "python -m pytest -q"
    return result


def run_route(project: Path, rel: str, mode: str = "file") -> dict:
    if str(mode) == "tests":
        return run_tests(Path(project))
    return run_file(Path(project), rel)
