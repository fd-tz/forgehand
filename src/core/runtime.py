"""运行形态：源码运行 vs 打包成 exe（PyInstaller）。

为什么要单独一层：
    源码运行时"项目根"就是 `src/` 的爷爷目录，配置、.harness、缓存都写在那里；
    打包成 exe 后 `__file__` 指向临时解包目录（每次启动都变），
    往那里写配置等于每次重启都丢。所以必须把两个根分开：

        app_root()     可写根：exe 所在目录（绿色便携）或源码项目根
        bundle_root()  只读资源根：PyInstaller 的 _MEIPASS；源码运行时同 app_root

另外，打包版**不自带 Python 解释器给子进程用**：验收要跑的是用户项目
自己的 pytest / ruff（依赖他本机的环境），不是 exe 里那份。所以这里还要
负责找到"本机真正的 python"，找不到就给出能照着做的错误，而不是
让模型看到一句"命令不存在: python"然后反复改代码。
"""
from __future__ import annotations

import threading

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

# 候选解释器探测结果（缓存，避免每次验收都起一个进程）。
_PROBE: dict[str, str] = {}


def _probe_python(candidate: str) -> str | None:
    """真正执行一次，返回它自报的 sys.executable；跑不了返回 None。

    为什么不能只看 `shutil.which("python")`：
    1. Windows 的 App Execution Alias 会在
       `%LOCALAPPDATA%\\Microsoft\\WindowsApps\\python.exe` 放一个存根，
       存在但一跑就弹商店 / 返回非 0；
    2. 即使能用，别名指向的也不是最终解释器路径，日志与报错里会对不上。

    用 `print(sys.executable)` 探测一次，两个问题一起解决。
    """
    if candidate in _PROBE:
        return _PROBE[candidate] or None
    resolved = ""
    try:
        proc = subprocess.run(
            [candidate, "-c", "import sys;print(sys.executable)"],
            capture_output=True, text=True, timeout=10)
        if proc.returncode == 0:
            lines = [line.strip() for line in (proc.stdout or "").splitlines()
                     if line.strip()]
            if lines and Path(lines[-1]).is_file():
                resolved = lines[-1]
    except (OSError, subprocess.SubprocessError):
        resolved = ""
    _PROBE[candidate] = resolved
    return resolved or None


def is_frozen() -> bool:
    """是否运行在 PyInstaller 打出的 exe 里。"""
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """可写根目录：exe 同级目录；源码运行时是仓库根。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def bundle_root() -> Path:
    """只读资源根目录：exe 里是 _MEIPASS，源码运行时等于 app_root。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base)
    return app_root()


def resource_path(*parts: str) -> Path:
    """定位随包分发的只读资源（prompt 模板 / 配置样例等）。"""
    return bundle_root().joinpath(*parts)


def data_path(*parts: str) -> Path:
    """定位用户可写数据（config.json / .harness / .agent_logs）。"""
    return app_root().joinpath(*parts)


def _is_python_name(name: str) -> bool:
    stem = name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if stem.endswith(".exe"):
        stem = stem[:-4]
    return stem in ("python", "python3", "py")


def venv_python(project: Path | None) -> str | None:
    """项目自带的虚拟环境解释器（Windows 在 Scripts，POSIX 在 bin）。"""
    if project is None:
        return None
    for rel in ("Scripts/python.exe", "bin/python", "bin/python3"):
        candidate = Path(project) / ".venv" / rel
        if candidate.is_file():
            return str(candidate)
    return None


_configured_python = ""


def configure_python(path: str) -> None:
    """启动时把 config.runtime.python 记进来（显式指定优先于自动探测）。"""
    global _configured_python
    _configured_python = str(path or "").strip()


def python_executable(project: Path | None = None,
                      configured: str = "") -> str | None:
    """找本机真实可用的 Python 解释器。

    顺序：显式配置 → 项目 .venv → PATH 上的 python/python3 → Windows py 启动器。
    打包版**不返回 sys.executable**：那是 exe 自己，不是 Python。
    """
    if configured:
        text = str(configured).strip()
        if text and Path(text).is_file():
            return text
    if _configured_python and Path(_configured_python).is_file():
        return _configured_python
    found = venv_python(project)
    if found:
        return found
    if not is_frozen():
        return sys.executable
    for name in ("python", "python3", "py"):
        located = shutil.which(name)
        if not located:
            continue
        resolved = _probe_python(located)
        if resolved:
            return resolved
    return None


def translate_python(argv: list[str], project: Path | None = None,
                     configured: str = "") -> list[str]:
    """把命令里的 python / python3 / py 换成真实解释器路径。

    只动 argv[0]，其余参数原样保留 —— `-m pytest`、`-c "..."` 都不受影响。
    找不到解释器时抛 RuntimeError，由沙箱层转成可读的验收失败。
    """
    if not argv:
        return argv
    if not _is_python_name(argv[0]):
        return argv
    exe = python_executable(project, configured)
    if exe is None:
        raise RuntimeError(
            "打包版找不到可用的 Python 解释器。验收命令需要用本机 Python 跑"
            "（项目自己的依赖在它里面）。请任选一种："
            "① 在项目里建 .venv 并 pip install -r 依赖；"
            "② 把 Python 加进 PATH；"
            "③ 在 config.json 里设置 runtime.python 为解释器的绝对路径。")
    return [exe, *argv[1:]]


def _copy_clr_bridge(src: Path, temp_root: Path) -> Path | None:
    """把 pythonnet 的 runtime 文件复制到 ASCII 目录；返回复制后的包路径。

    只复制 `runtime/` 下那几个文件，不整包 copytree —— 打包后模块代码在
    PYZ 里、包目录只有 data 文件，整包复制既没必要也更容易失败。
    pythonnet 只用 `__file__` 的父目录去拼 `runtime/Python.Runtime.dll`，
    所以 `__init__.py` 不必真实存在。
    """
    global _LAST_BRIDGE_ERROR
    target = Path(temp_root) / "pythonnet"
    runtime_dir = target / "runtime"
    try:
        runtime_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _LAST_BRIDGE_ERROR = f"建目录失败 {runtime_dir}: {exc}"
        return None
    names = ("Python.Runtime.dll", "Python.Runtime.deps.json",
             "Python.Runtime.xml")
    for name in names:
        source = Path(src) / "runtime" / name
        if not source.is_file():
            continue
        try:
            shutil.copy2(source, runtime_dir / name)
        except OSError as exc:
            _LAST_BRIDGE_ERROR = f"复制 {name} 失败: {exc}"
            return None
    if not (runtime_dir / "Python.Runtime.dll").is_file():
        _LAST_BRIDGE_ERROR = "复制后找不到 Python.Runtime.dll"
        return None
    return target


_BRIDGE_TRIES: list[str] = []


def ascii_temp_root() -> Path | None:
    """找一个纯 ASCII 的可写临时目录给 .NET 桥接用。

    不能用 `tempfile.gettempdir()`：它可能被 TMP/TEMP 指到中文工作区
    （实测就是这样），复制过去仍然解析不了程序集。
    """
    _BRIDGE_TRIES.clear()
    candidates = [os.environ.get("LOCALAPPDATA"), r"C:\ProgramData",
                  r"C:\Windows\Temp", r"C:\Temp",
                  str(Path(os.environ.get("SystemDrive", "C:") + "\\forgehand"))]
    for raw in candidates:
        if not raw:
            _BRIDGE_TRIES.append("(空环境变量)")
            continue
        path = Path(raw)
        if not path.as_posix().isascii():
            _BRIDGE_TRIES.append(f"{raw}: 不是 ASCII 路径")
            continue
        target = path / "forgehand-clr"
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            _BRIDGE_TRIES.append(f"{target}: {exc}")
            continue
        if target.is_dir():
            return target
        _BRIDGE_TRIES.append(f"{target}: 建好了但不是目录")
    return None


_LAST_BRIDGE_ERROR = ""


def bridge_status() -> str:
    """最近一次 CLR 桥接的结论，自检 / 日志用。"""
    return _LAST_BRIDGE_ERROR or "ok"


def prepare_clr_bridge() -> str:
    """非 ASCII 安装路径下，给 .NET 桥接准备一份 ASCII 副本。

    返回实际使用的 pythonnet 包路径；不需要 / 失败返回空串。
    只在 Windows + 打包形态 + 路径含非 ASCII 字符时动作。

    关键点：pythonnet 是用 `Path(__file__).parent / "runtime" / "Python.Runtime.dll"`
    定位程序集的，而打包后 `__file__` 指向 `_MEIPASS/pythonnet/__init__.py`
    （路径含中文）。所以这里复制一份到纯英文临时目录，再把模块的
    `__file__` 改指过去 —— 不动 sys.path，也不用重新 import 整个包。
    """
    global _LAST_BRIDGE_ERROR
    if os.name != "nt" or not is_frozen():
        _LAST_BRIDGE_ERROR = ""
        return ""
    root = app_root()
    if root.as_posix().isascii():
        _LAST_BRIDGE_ERROR = ""
        return ""

    src = resource_path("pythonnet")
    if not (src / "runtime" / "Python.Runtime.dll").is_file():
        _LAST_BRIDGE_ERROR = f"包里没有 pythonnet 运行库: {src}"
        return ""
    bridge_root = ascii_temp_root()
    if bridge_root is None:
        _LAST_BRIDGE_ERROR = ("找不到可写的纯英文临时目录: "
                              + " | ".join(_BRIDGE_TRIES))
        return ""
    key = hashlib.sha1(str(src).encode("utf-8")).hexdigest()[:8]
    target = _copy_clr_bridge(src, bridge_root / key)
    if target is None:
        return ""
    try:
        import pythonnet

        pythonnet.__file__ = str(target / "__init__.py")
    except Exception as exc:
        _LAST_BRIDGE_ERROR = f"import pythonnet 失败: {exc}"
        return ""
    _LAST_BRIDGE_ERROR = ""
    return str(target)


def describe() -> dict[str, str]:
    """自检 / --version 用的运行形态摘要。"""
    return {
        "mode": "exe" if is_frozen() else "source",
        "app_root": str(app_root()),
        "bundle_root": str(bundle_root()),
        "python": python_executable() or "（未找到）",
        "os": os.name,
    }


_CONSOLE_ATTACHED = False


def attach_console() -> bool:
    """windowed exe 从 cmd 启动时，把输出接回父控制台。

    双击启动没有父控制台，AttachConsole 会失败，此时走 app.log；
    从 cmd / PowerShell 启动则按父进程的 stdout 句柄决定：
      - 句柄是控制台 → CONOUT$（print 显示在窗口里）
      - 句柄被重定向到文件/管道 → 用 msvcrt 重新包成文本流（`> out.txt` 不丢）
    """
    global _CONSOLE_ATTACHED
    if os.name != "nt" or sys.stdout is not None:
        return False
    try:
        import ctypes
        import msvcrt

        kernel32 = ctypes.windll.kernel32
        if not kernel32.AttachConsole(-1):   # ATTACH_PARENT_PROCESS
            return False
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if handle and kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
            if sys.stdin is None:
                sys.stdin = open("CONIN$", "r", encoding="utf-8",
                                 errors="replace")
        elif handle:
            fd = msvcrt.open_osfhandle(handle, os.O_WRONLY)
            sys.stdout = os.fdopen(fd, "w", encoding="utf-8", buffering=1,
                                   errors="replace")
            sys.stderr = sys.stdout
        else:
            return False
        _CONSOLE_ATTACHED = True
        return True
    except Exception:
        return False


def has_console() -> bool:
    """当前进程有没有可写的控制台（双击启动时为 False）。"""
    if _CONSOLE_ATTACHED:
        return True
    try:
        return bool(sys.stdout is not None and sys.stdout.isatty())
    except Exception:
        return False


def ensure_stdout() -> str:
    """无控制台启动（windowed exe）时给 stdout/stderr 找个落点。

    打包成窗口程序后 `sys.stdout is None`，任何 print 都会直接
    AttributeError —— 而 UI 没起来时用户看不到任何提示。这里把输出
    接到 `<exe 目录>/.harness/app.log`，既救回崩溃信息，也留一份可查日志。

    返回日志路径（有真实控制台时返回空串）。
    """
    if sys.stdout is not None and sys.stderr is not None:
        return ""
    return redirect_streams()


def redirect_streams() -> str:
    """把 stdout/stderr 接到 .harness/app.log（返回路径；失败返回空串）。"""
    path = data_path(".harness") / "app.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        return ""
    sys.stdout = handle
    sys.stderr = handle
    return str(path)


def hide_console_if_owned() -> bool:
    """双击启动时把自己创建的终端窗口藏起来（从 cmd 启动则保持可见）。

    判断依据：GetConsoleProcessList 只数到 1 个进程，说明这个控制台是
    本进程新建的（资源管理器双击），而不是复用的 shell 控制台。
    这样 GUI 优先的体验与命令行能力就不冲突了 —— 不用做成 windowed
    exe（那会让 CLI 输出彻底消失，也更容易被安全软件误报）。
    """
    if os.name != "nt":
        return False
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        buffer = (ctypes.c_uint32 * 2)()
        count = kernel32.GetConsoleProcessList(buffer, 2)
        if count != 1:
            return False
        handle = kernel32.GetConsoleWindow()
        if not handle:
            return False
        user32.ShowWindow(handle, 0)      # SW_HIDE
        return True
    except Exception:
        return False


def close_splash() -> None:
    """关闭 PyInstaller 启动画面；非打包环境或没有 splash 时静默忽略。"""
    _SPLASH_CLOSED.set()
    try:
        import pyi_splash  # type: ignore[import-not-found]

        pyi_splash.close()
    except Exception:
        pass


_SPLASH_CLOSED = threading.Event()


def splash_closed() -> threading.Event:
    """给 entry 的 Tk 进度窗用：close_splash 时统一收窗。"""
    return _SPLASH_CLOSED
