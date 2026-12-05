"""交互式菜单：不用记指令也能用。

为什么单独做一个：
    命令行能力是全的，但每次都要手打 `--pipeline T-001` 这类参数，
    还得先记住任务 ID 和每个开关的语义。对"只想让它干活"的人来说，
    门槛不在功能，在记忆。

用纯 input() 而不是 curses：
    Windows 的 Python 通常没有 _curses，引入它等于把最常用的平台排除掉。
    数字菜单在任何终端都能跑，代价只是没那么花哨。
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from . import terminal as ui

ITEMS: list[tuple[str, str]] = [
    ("1", "新建任务并执行"),
    ("2", "读取项目概览（只读）"),
    ("3", "查看任务状态"),
    ("4", "续跑阻塞的任务"),
    ("5", "设置 / 更新 API Key"),
    ("6", "更多功能（自检 / 日志 / 过程展示 / 串行编排）"),
    ("7", "Web 工作台（编辑项目 / 跑任务 / 实时日志）"),
    ("0", "退出"),
]


def _pause() -> None:
    """操作完停一下，否则结果一闪而过。"""
    try:
        input("\n按回车继续…")
    except (EOFError, KeyboardInterrupt):
        pass


def _load_or_warn():
    """载入 loop；环境没配好时给出可执行的下一步，而不是抛栈。"""
    from .. import main as mainmod

    try:
        return mainmod._load_loop()
    except Exception as exc:
        ui.fail(f"还不能用: {exc}")
        ui.step("请先选【6】设置 API Key，或选【7】看环境自检")
        return None


def _choose(loop, candidates, prompt: str):
    """列出候选让用户选；只有一个就直接选它，不多问。"""
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    print()
    for index, task in enumerate(candidates, 1):
        ui.kv(f"  {index}", f"{task.id} [{task.status}] {task.title}")
    raw = input(f"{prompt}（1-{len(candidates)}，回车取消）: ").strip()
    if not raw.isdigit():
        return None
    index = int(raw)
    return candidates[index - 1] if 1 <= index <= len(candidates) else None


def action_status() -> None:
    from .. import main as mainmod

    mainmod.cmd_status()


def action_new_task() -> None:
    """新建任务，并当场问清楚怎么跑 —— 建完不跑容易忘了有这回事。"""
    from .. import main as mainmod
    from ..harness.tasks import Task

    title = input("\n任务标题: ").strip()
    if not title:
        ui.warn("标题为空，已取消")
        return

    loop = _load_or_warn()
    if loop is None:
        return
    task = Task(id=mainmod._next_task_id(loop.tasks), title=title,
                acceptance=dict(mainmod.DEFAULT_ACCEPTANCE))
    loop.tasks.add(task)
    ui.ok(f"已新建任务 {task.id}: {title}")
    ui.warn("默认验收命令是 pytest + ruff；复杂任务建议先编辑 "
            ".harness/tasks.json 补上 assert_points")

    print("\n  回车 = 直接执行（单 Agent）")
    print("  p    = 串行编排（先拆子任务）")
    print("  n    = 只创建，稍后再说")
    choice = input("选择（回车=执行）: ").strip().lower()
    if choice == "n":
        return
    if choice == "p":
        mainmod.cmd_pipeline(task.id)
    else:
        mainmod.cmd_run(None, False)


def action_run_next() -> None:
    from .. import main as mainmod

    mainmod.cmd_run(None, False)


def action_pipeline() -> None:
    from .. import main as mainmod

    loop = _load_or_warn()
    if loop is None:
        return
    pending = [t for t in loop.tasks.tasks if t.status == "pending"]
    task = _choose(loop, pending, "要编排哪个任务")
    if task is None:
        ui.warn("没有可编排的任务（pending 状态的才行）")
        return
    mainmod.cmd_pipeline(task.id)


def action_resume() -> None:
    """续跑：只列出真的能续的，避免用户对着"没有可续任务"发呆。"""
    from .. import main as mainmod

    loop = _load_or_warn()
    if loop is None:
        return
    resumable = [t for t in loop.tasks.tasks if t.can_resume]
    if not resumable:
        ui.warn("没有可续跑的任务。只有因 token / 轮次 / 单轮步数上限而停的才可续；"
                "验收失败的任务再给额度只会重复烧钱。")
        return
    task = _choose(loop, resumable, "续跑哪个")
    if task is None:
        return
    mainmod.cmd_resume(task.id)


def action_set_key() -> None:
    from .. import main as mainmod

    ui.step("Key 从输入读取（不回显也不会进命令行历史）")
    mainmod.cmd_set_key()


def action_bootstrap() -> None:
    import subprocess
    import sys

    from ..core import runtime

    if runtime.is_frozen():
        ui.warn("打包版没有 bootstrap.py；自检请用 --version / --holes / --status")
        return
    root = runtime.app_root()
    subprocess.run([sys.executable, str(root / "bootstrap.py")])


def action_toggle_verbose() -> None:
    """切换过程展示。

    为什么要能关：一次任务几十行过程输出，跑批处理时会把屏幕刷满；
    而且过程展示是要 flush 的，在慢终端上反而拖慢速度。
    """
    from .. import main as mainmod

    mainmod.VERBOSE = not mainmod.VERBOSE
    ui.ok(f"过程展示已{'开启' if mainmod.VERBOSE else '关闭'}")


def action_logs() -> None:
    """把运行日志渲染成一份单文件 HTML —— 出问题时才看，所以必须离线可看。"""
    from .. import main as mainmod

    mainmod.cmd_logs()


def action_ui() -> None:
    from .. import main as mainmod

    mainmod.cmd_ui()


def action_serve() -> None:
    """启动实时日志面板；Ctrl+C 回到菜单。"""
    from .. import main as mainmod

    mainmod.cmd_serve()


def action_read_project() -> None:
    """读取项目概览：默认当前目录，回车即可。"""
    from .. import main as mainmod

    print(f"\n当前目录: {Path.cwd()}")
    raw = input("项目路径（回车=当前目录）: ").strip()
    mainmod.cmd_read_project(raw or ".")


def action_more() -> None:
    """把低频功能收进二级菜单，主菜单保持 6 项。"""
    while True:
        print("\n  1) 环境自检")
        print("  2) 生成日志时间线（HTML）")
        print("  3) 切换过程展示")
        print("  4) 串行编排执行")
        print("  5) 执行下一个待办任务")
        print("  6) 实时日志面板（--serve）")
        print("  0) 返回")
        choice = input("选择（回车=返回）: ").strip()
        if choice in ("", "0"):
            return
        action = {
            "1": action_bootstrap,
            "2": action_logs,
            "3": action_toggle_verbose,
            "4": action_pipeline,
            "5": action_run_next,
            "6": action_serve,
        }.get(choice)
        if action is None:
            ui.warn(f"没有这个选项: {choice}")
        else:
            action()


ACTIONS: dict[str, Callable[[], None]] = {
    "1": action_new_task,
    "2": action_read_project,
    "3": action_status,
    "4": action_resume,
    "5": action_set_key,
    "6": action_more,
    "7": action_ui,
}


def run_menu() -> int:
    """菜单主循环。任何一项出错都不该让整个菜单崩掉。"""
    while True:
        print()
        ui.title("Forgehand · 锻匠")
        from .. import main as mainmod

        flag = "开" if mainmod.VERBOSE else "关"
        for key, label in ITEMS:
            # f-string 里不能再嵌套跨行表达式，先算好再拼
            print(f"  {key}) {label.replace('{flag}', flag)}")
        try:
            choice = input("\n选择（回车=1 新建并执行）: ").strip() or "1"
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if choice == "0":
            return 0
        action = ACTIONS.get(choice)
        if action is None:
            ui.warn(f"没有这个选项: {choice}")
            continue
        try:
            action()
        except Exception as exc:
            ui.fail(f"出错了: {type(exc).__name__}: {exc}")
        _pause()
