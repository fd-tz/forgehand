"""
bootstrap.py —— 永远不动的最小启动脚本。

用途：当系统把自己改坏、依赖装乱、配置写错时，用它把项目恢复到"能启动"的状态。
本文件不参与自修改，也不被任何 Agent 写入。

用法：
    python bootstrap.py            # 检查环境并打印状态
    python bootstrap.py --reset    # 清空 .agent_cache 与 .worktrees（保留 .harness）
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REQUIRED_FILES = [
    "pyproject.toml",
    "config.example.json",
    "src/main.py",
    "src/core/config.py",
    "src/harness/tasks.py",
]
REQUIRED_DIRS = [".harness", "src", "tests"]


def check() -> list[str]:
    """返回缺失项的列表；为空表示环境完整。"""
    missing: list[str] = []
    for rel in REQUIRED_FILES:
        if not (ROOT / rel).is_file():
            missing.append(f"缺少文件: {rel}")
    for rel in REQUIRED_DIRS:
        if not (ROOT / rel).is_dir():
            missing.append(f"缺少目录: {rel}")
    if not (ROOT / "config.json").is_file():
        missing.append("未找到 config.json，请复制 config.example.json 并填入 Key")
    else:
        try:
            from src.core import config as cfgmod

            for item in cfgmod.upgrade_config():
                print(f"[!] 配置已更新: {item}")
        except Exception as exc:              # 配置问题不该挡住自检
            print(f"[!] 配置检查跳过: {exc}")
    return missing


def check_ruff() -> bool:
    """验收会跑 ruff 静态检查；没装的话那条命令必然失败且看不懂原因。"""
    import subprocess

    try:
        return subprocess.run([sys.executable, "-m", "ruff", "--version"],
                              capture_output=True, text=True).returncode == 0
    except Exception:
        return False


def reset() -> None:
    """清空可再生的运行时目录，保留 .harness（那是真实进度，不能丢）。"""
    for rel in [".agent_cache", ".worktrees"]:
        target = ROOT / rel
        if target.is_dir():
            shutil.rmtree(target)
            print(f"已清空: {rel}")
        else:
            print(f"不存在，跳过: {rel}")


def main() -> int:
    if "--reset" in sys.argv:
        reset()
        return 0

    print("Forgehand（锻匠）· bootstrap 自检")
    print(f"项目根目录: {ROOT}")
    print(f"Python: {sys.version.split()[0]}  平台: {sys.platform}")

    sys.path.insert(0, str(ROOT))
    from src.core import sandbox, winjob

    if sandbox.limits_available():
        print("[OK] 沙箱 rlimit 完整：CPU / 内存 / 进程数 / 文件大小 全生效")
    elif sandbox.IS_WINDOWS:
        if winjob.available():
            print("[OK] 沙箱 Job Object 完整：CPU 时间 / 内存 / 活跃进程数 生效")
        else:
            print("[降级] 沙箱仅强制超时与输出截断（Job Object 不可用）")
            print("       常见原因：系统早于 Windows 10 1607，或父进程已在 Job 中")
            print("       其余功能一致；如需完整沙箱请用 WSL")
    else:
        print(f"\n[不支持] 平台 {sys.platform}：目前支持 Windows / Linux / macOS。")
        return 1

    if check_ruff():
        print("[OK] ruff 可用（验收的静态检查）")
    else:
        print("[!]  未安装 ruff，验收时 `python -m ruff check` 会失败（pip install ruff）")

    missing = check()
    if missing:
        print("\n[问题]")
        for item in missing:
            print(f"  - {item}")
        return 1

    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    print(f"\n[OK] 模型: {cfg['model']['model']}")
    print(f"[OK] 工作区: {cfg['workspace']}")
    budget = cfg.get("budget", {})
    # 把预算打出来：这是最容易和实际对不上的一项。
    # 用户报告"上限 50000"而代码默认 500000 —— 因为 config.json 是旧的，
    # 覆盖掉了代码默认值。看得见数字才排查得动。
    print(f"[OK] 单任务预算: {budget.get('per_task_tokens', '?')} token"
          f"（每个任务独立，多角色编排不共用）")
    print("[OK] 环境完整，可运行: python -m src.main --help")
    return 0


if __name__ == "__main__":
    sys.exit(main())
