"""PyInstaller 入口：把打包根加进 sys.path，再交给 src.main。

为什么单独一个文件而不是直接打 src/main.py：
    项目用的是包内相对导入（`from .core import ...`），以脚本方式启动
    `src/main.py` 会直接 `ImportError: attempted relative import with no
    known parent package`。这个入口只做一件事：找到随包代码的位置，
    把它加到 sys.path 最前面，然后 `from src.main import main`。

三种布局都要兼容：
    onefile       源码在 sys._MEIPASS/src
    onedir        源码在 exe 同级 _internal/src（PyInstaller 6+）
    开发机直接跑  源码在仓库根
"""
from __future__ import annotations

import sys
from pathlib import Path


def _find_package_root() -> Path:
    """找到包含 src/ 的那一层目录。"""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        candidates.append(Path(meipass))
    here = Path(__file__).resolve().parent
    exe_dir = Path(sys.executable).resolve().parent
    candidates += [here, exe_dir, exe_dir / "_internal", here / "_internal"]
    for candidate in candidates:
        if (candidate / "src").is_dir():
            return candidate
    return meipass and Path(meipass) or here


def main() -> int:
    root = _find_package_root()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    # 原生崩溃（如 DLL）也留下栈，不要把 exe 变成静默消失。
    try:
        import faulthandler
        crash_dir = Path(root) / ".harness"
        crash_dir.mkdir(parents=True, exist_ok=True)
        _fh = open(crash_dir / "faulthandler.log", "a", buffering=1, encoding="utf-8")
        faulthandler.enable(_fh)
    except Exception:
        pass
    # 只使用 PyInstaller 自带 splash。Tk 进度窗与 splash 叠加会触发
    # tcl86t.dll 的 APPCRASH（0x80000003），这里不再启动第二个 GUI 线程。
    try:
        import pyi_splash  # type: ignore[import-not-found]

        pyi_splash.close()
    except Exception:
        pass
    from src.main import main as app_main

    return app_main()


if __name__ == "__main__":
    sys.exit(main())
