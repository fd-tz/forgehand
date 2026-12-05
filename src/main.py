"""Forgehand（锻匠）命令行入口。

    python -m src.main --init                 # 生成配置与任务文件
    echo '<Key>' | python -m src.main --set-key   # 存入 Key（钥匙串优先，从 stdin 读）
    python -m src.main --status               # 查看任务统计
    python -m src.main "做一个贪吃蛇"          # 新增任务并跑一轮
    python -m src.main --run                  # 跑下一个待办任务
    python -m src.main --all                  # 连续推进直到阻塞或完成
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

from .core import config as cfgmod
from .core import profile as profilemod
from .core import project_reader
from .core import runtime as runtime_mod
from .core import sandbox
from .core.guard import BudgetExceeded
from .core.llm import LLMError
from .harness.loop import RalphLoop
from .harness.tasks import Task, TaskStore
from .ui import terminal as ui

# 打包成 exe 后 __file__ 在临时解包目录，不能拿它当项目根。
ROOT = runtime_mod.app_root()
# 默认验收：pytest 证明"能跑"，ruff 证明"不是垃圾"。
# 只有 pytest 的话，像 `cells = {}` + `del cells` 这种为消告警而写的死代码
# 会一路留到有人手动读代码才发现 —— 测试根本覆盖不到那种分支。
LINT_SELECT = "F401,F841,E722"
DEFAULT_ACCEPTANCE = {
    "commands": [
        "python -m pytest tests/ -q",
        f"python -m ruff check src/ tests/ --select {LINT_SELECT}",
    ],
    "assert_points": ["（请在开工前人工补充断言点）"],
}

# 文字场景没有 pytest 可跑：验收 = 文字 lint + LLM 评审。
# commands 留空是刻意的 —— 让用户看见"这个场景不跑命令"，
# 而不是塞一条 `python -c pass` 假装有命令。
DEFAULT_TEXT_ACCEPTANCE = {
    "commands": [],
    "assert_points": ["内容覆盖任务要求", "没有重复句与空泛套话"],
    "judge": True,
}


def default_acceptance(profile: str = "code") -> dict:
    """按场景给默认验收标准。"""
    if profile == "code":
        return json.loads(json.dumps(DEFAULT_ACCEPTANCE))
    return json.loads(json.dumps(DEFAULT_TEXT_ACCEPTANCE))


def _next_task_id(store: TaskStore) -> str:
    """生成下一个任务 ID：T-001 递增。"""
    used = [t.id for t in store.tasks if t.id.startswith("T-")]
    numbers = [int(t[2:]) for t in used if t[2:].isdigit()]
    return f"T-{max(numbers) + 1:03d}" if numbers else "T-001"


# 由 main() 按 --quiet 设置；命令函数据此决定是否展示过程。
# 用模块级开关而不是层层传参：这些命令函数签名已经够多了，
# 再加一个参数会让每个调用点都得改一遍。
VERBOSE = True


def _load_loop(verbose: bool | None = None) -> RalphLoop:
    """构造循环驱动器；缺 Key 时交互式补一次，脚本模式仍明确报错。

    以前缺 Key 会直接失败，用户得先退出、记命令、再跑 --set-key。
    现在终端里第一次跑任务时直接问一次，存好继续 —— 少三步。
    非交互环境（CI / 管道）不弹提示，保持可预测。
    """
    from .ui.progress import ProgressRenderer

    conf = cfgmod.load_config()
    try:
        key = cfgmod.get_api_key()
    except RuntimeError:
        if sys.stdin is None or not getattr(sys.stdin, "isatty", lambda: False)():
            raise
        ui.warn("还没有 API Key，先填一次（只存本机，不回显）")
        key = read_key_from_stdin()
        if not key:
            raise RuntimeError(
                "未输入 API Key。可用 --set-key 设置，或设置环境变量 "
                "FORGEHAND_DEEPSEEK_KEY（旧名 AGENTFORGE_DEEPSEEK_KEY 仍兼容）")
        where = cfgmod.set_api_key(key)
        ui.ok(f"Key 已保存（{where}）")

    show = VERBOSE if verbose is None else verbose
    return RalphLoop(conf, ROOT, key,
                     progress=ProgressRenderer(verbose=show))


def ensure_first_run() -> None:
    """首次运行自动补好配置与交接文件；只交互式执行，避免污染测试/CI。"""
    stdin = sys.stdin
    if stdin is None or not getattr(stdin, "isatty", lambda: False)():
        return
    if not cfgmod.CONFIG_PATH.is_file():
        try:
            path = cfgmod.init_config()
            ui.ok(f"首次运行：已生成默认配置 {path}")
        except OSError as exc:
            ui.warn(f"配置初始化失败（不影响继续）: {exc}")
    for item in _ensure_harness_files():
        ui.ok(item)
    profilemod.ensure_profile_dirs(ROOT)


def _is_bare_invocation(args: argparse.Namespace) -> bool:
    """是否是一次"什么都没给"的调用。

    裸跑进菜单而不是打印 help：help 只解决"有哪些参数"，
    解决不了"我现在该干哪一步"。给菜单更省事。
    """
    return not any([args.description, args.init, args.set_key, args.status,
                    args.run, args.all, args.version, args.pipeline, args.logs,
                    args.quiet, args.cost, getattr(args, "profile", None),
                    getattr(args, "holes", False), getattr(args, "menu", False),
                    getattr(args, "diagnose", False),
                    getattr(args, "read_project", None), args.resume is not None])


def _ensure_harness_files() -> list[str]:
    """补齐 .harness 交接文件；返回本次新建项的说明。"""
    harness = ROOT / ".harness"
    harness.mkdir(exist_ok=True)
    created: list[str] = []
    tasks_file = harness / "tasks.json"
    if not tasks_file.is_file():
        TaskStore(tasks_file).save()
        created.append(f"任务文件: {tasks_file}")
    lessons_file = harness / "lessons.md"
    if not lessons_file.is_file():
        lessons_file.write_text("# lessons.md —— 经验库\n", encoding="utf-8")
        created.append(f"经验库: {lessons_file}")
    progress_file = harness / "progress.md"
    if not progress_file.is_file():
        progress_file.write_text("# progress.md —— 每轮进度\n", encoding="utf-8")
        created.append(f"进度文件: {progress_file}")
    return created


def cmd_init() -> int:
    """初始化配置与 .harness 交接文件（首次运行已自动做，无需手动）。"""
    path = cfgmod.init_config()
    ui.ok(f"配置文件: {path}")
    for item in _ensure_harness_files():
        ui.ok(item)
    # 场景目录：让用户能直接改 prompt 模板与场景配置，不用动 Python 代码
    profilemod.ensure_profile_dirs(ROOT)
    ui.ok(f"场景目录: {ROOT / profilemod.PROFILE_DIR_NAME} 与 "
          f"{ROOT / profilemod.PROMPT_DIR_NAME}")
    ui.warn("下一步：python -m src.main \"做一个贪吃蛇\"（缺 Key 会提示填写）")
    return 0


def read_key_from_stdin() -> str:
    """从 stdin 读 Key：管道输入直接读，交互式则关闭回显。

    不接受命令行参数 —— 参数会被写进 shell history，也能被 ps 看到。
    """
    if sys.stdin is not None and getattr(sys.stdin, "isatty", lambda: False)():
        import getpass
        typed = getpass.getpass("请输入 API Key（不回显）: ")
    else:
        typed = sys.stdin.read()
    return typed.strip()


def cmd_set_key() -> int:
    """写入 Key 并反馈存储方式。"""
    key = read_key_from_stdin()
    if not key:
        ui.fail("未读到 Key。用法: echo '<Key>' | python -m src.main --set-key")
        return 1
    # 实际踩过：PowerShell 管道带入不可见 Unicode 字符，直到发请求才报
    # "latin-1 codec can't encode..."，完全看不出是 Key 的问题。这里提前拦住。
    if not key.isascii():
        ui.fail("Key 含非 ASCII 字符（常见于复制时带入全角符号或隐藏字符）。"
                "请只粘贴 sk- 开头的 ASCII Key 后重试。")
        return 1
    where = cfgmod.set_api_key(key)
    ui.ok(f"Key 已保存（方式: {where}，长度 {len(key)}）")
    if where == "file":
        if os.name == "posix":
            ui.warn("降级为本地文件存储，权限已设为 0o600；请勿提交到 git")
        else:
            ui.warn("降级为本地文件存储（Windows 下 chmod 不生效，依赖用户目录 ACL）；请勿提交到 git")
    return 0


def cmd_control(*, pause: bool = False, resume: bool = False,
                instruct: str | None = None) -> int:
    """发送运行中控制信号。写 .harness/control.json，由循环下一步读取。"""
    from .core.control import ControlChannel

    channel = ControlChannel(ROOT)
    if pause:
        channel.set_paused(True)
        ui.ok("已发送暂停信号。正在运行的任务会在当前步骤结束后停下；"
              "用 --continue 恢复。")
        return 0
    if resume:
        channel.set_paused(False)
        ui.ok("已发送继续信号。若任务本来没暂停，则只是清除了暂停标记。")
        return 0
    if instruct:
        if not instruct.strip():
            ui.fail("补充指令不能为空")
            return 2
        channel.add_instruction(instruct)
        ui.ok("已排队一条补充指令，任务下一步会把它注入对话。")
        return 0
    ui.fail("没有控制动作（--pause / --continue / --instruct）")
    return 2


def cmd_status() -> int:
    """打印任务统计、依赖状态与最近几轮记忆（v1.8）。"""
    from .core import memory

    store = TaskStore(ROOT / ".harness" / "tasks.json")
    ui.title("任务状态")
    ui.kv("总计", len(store.tasks))
    print(f"  {store.summary()}")
    for task in store.tasks:
        tag = f" [{task.profile}]" if task.profile else ""
        ui.kv(task.id, f"[{task.status}]{tag} {task.title}")
    recent = memory.rounds(ROOT)[-3:]
    if recent:
        print()
        ui.kv("最近三轮", "")
        for record in recent:
            print("  " + str(record.get("line", ""))[:160])
    print()
    views = memory.describe(ROOT)
    ui.kv("记忆", f"{views['rounds']} 轮 / {views['chunks']} 块 / "
                  f"{views['files']} 个文件指纹 · {views['views']}")
    return 0


def cmd_read_project(path: str | None = ".") -> int:
    """只读打印项目概览：结构 + 关键文件开头 + Python 符号。

    为什么单独做入口：第一次接触一个项目时，用户自己也需要"先看全貌"。
    它不跑模型、不写盘、不要求 Key，和 Agent 用的是同一份读取实现。
    """
    try:
        summary = project_reader.summarize_project(Path(path or "."))
    except ValueError as exc:
        ui.fail(str(exc))
        return 1
    print(summary.text)
    suffix = "（列表已截断）" if summary.truncated else ""
    ui.kv("统计", f"{summary.files} 文件 / {summary.dirs} 目录{suffix}")
    return 0


def cmd_holes() -> int:
    """打印固定小洞清单（实现见 ui/commands.py，这里只做 CLI 入口）。"""
    from .ui.commands import print_holes

    return print_holes()


def cmd_diagnose() -> int:
    """写 diagnose.txt 并打印：启动不了时先跑这个。"""
    from .ui.commands import diagnose_report

    return diagnose_report()


def cmd_cost() -> int:
    """打印上次运行的成本明细。

    为什么要有这个入口：优化到底有没有用，只能靠数字证明。
    有了它才能回答"命中率多少、哪一步最贵、每百万单价多少"，
    而不是凭"感觉变快了"。
    """
    import json as _json

    cfg = cfgmod.load_config() if hasattr(cfgmod, "load_config") else cfgmod.DEFAULT_CONFIG
    log_cfg = cfg.get("logging", {})
    path = Path(log_cfg.get("dir", "./.agent_logs")) / "cost_last.json"
    if not path.is_file():
        ui.warn(f"还没有成本记录: {path}（跑一次任务后自动生成）")
        return 1

    raw = _json.loads(path.read_text(encoding="utf-8"))
    print()
    print("  调用次数      " + str(raw.get("calls", 0)))
    print(f"  token         {raw.get('total_tokens', 0)}"
          f"（输入 {raw.get('prompt_tokens', 0)} / 输出 {raw.get('completion_tokens', 0)}）")
    print(f"  缓存命中      {raw.get('hit_ratio', 0):.0%}（{raw.get('cached_tokens', 0)} token）")
    print(f"  花费          ≈¥{raw.get('cost_yuan', 0):.4f}")
    print(f"  每百万单价    ¥{raw.get('per_million', 0):.3f}")
    if raw.get("wall_ms") or raw.get("llm_rounds"):
        print(f"  LLM 耗时      {raw.get('wall_ms', 0) / 1000:.1f}s"
              f"（{raw.get('llm_rounds', 0)} 轮）")
    print()
    # CHG-34：A/B 固定四项口径 —— 轮数 / token / 命中率 / 耗时。
    # 百分比会骗人（分母变小时命中率虚高），所以命中 token 的绝对量一并给出。
    print(f"  A/B 观测      轮数 {raw.get('llm_rounds', 0)} | "
          f"token {raw.get('total_tokens', 0)} | "
          f"命中 {raw.get('hit_ratio', 0):.0%}（{raw.get('cached_tokens', 0)}） | "
          f"LLM 耗时 {raw.get('wall_ms', 0) / 1000:.1f}s")
    print()
    print("  参考：主流 harness 实测约 ¥0.11/百万（命中率 96%）")
    print()
    return 0


def cmd_logs() -> int:
    """把 .agent_logs 下的日志渲染成一份单文件 HTML。

    不引任何外部资源（无 CDN、无框架）—— 日志恰恰是出问题时才看，
    那时如果还依赖外网，页面就是一片空白。
    """
    from .core.logger import LogEvent, RunLogger

    cfg = cfgmod.load_config() if hasattr(cfgmod, "load_config") else cfgmod.DEFAULT_CONFIG
    log_cfg = cfg.get("logging", {})
    log_dir = Path(log_cfg.get("dir", "./.agent_logs"))

    if not log_dir.is_dir():
        ui.warn(f"还没有日志目录: {log_dir}（跑一次任务后自动生成）")
        return 0

    files = sorted(log_dir.glob("*.jsonl"))
    if not files:
        ui.warn(f"{log_dir} 下还没有日志文件")
        return 0

    # 复用 RunLogger 只做渲染：不落盘、不新建文件
    renderer = RunLogger(log_dir, enabled=False)
    for path in files:
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                data = json.loads(line)
                renderer.events.append(LogEvent(
                    ts=float(data.get("ts", 0)), level=data.get("level", "INFO"),
                    stage=data.get("stage", ""), message=data.get("message", ""),
                    task_id=data.get("task_id", ""), role=data.get("role", ""),
                    data=data.get("data", {})))
        except (OSError, ValueError) as exc:
            ui.warn(f"跳过无法读取的日志 {path.name}: {exc}")

    renderer.events.sort(key=lambda e: e.ts)
    out = renderer.render_html()
    ui.ok(f"已生成 {len(renderer.events)} 条日志的时间线: {out}")
    return 0


def cmd_serve(port: int = 8765) -> int:
    """启动本地实时日志面板，复用 .agent_logs 里的 jsonl。"""
    from .core import serve

    cfg = cfgmod.load_config()
    log_dir = Path((cfg.get("logging") or {}).get("dir", "./.agent_logs"))
    log_dir.mkdir(parents=True, exist_ok=True)
    server, _thread = serve.start_server(log_dir, port=port)
    actual = server.server_address[1]
    ui.ok(f"实时日志面板: http://127.0.0.1:{actual}")
    ui.warn("保持此窗口运行；另开终端执行 --run / --pipeline。Ctrl+C 停止。")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        ui.warn("已停止实时日志面板")
    finally:
        server.shutdown()
        server.server_close()
    return 0


def cmd_ui(port: int = 8787, project: str | None = None,
           window: str = "") -> int:
    """启动本地工作台并在独立窗口打开（实现见 ui/workbench.py）。"""
    from .ui.workbench import run_workbench

    return run_workbench(ROOT, cfgmod.load_config(), port=port,
                         project=project, window=window)


def cmd_pipeline(task_id: str) -> int:
    """串行编排：Planner 拆任务 → Coder → Tester → Reviewer 依次执行。"""
    try:
        loop = _load_loop()
    except RuntimeError as exc:
        ui.fail(str(exc))
        return 1

    ui.title("串行编排 · Planner → Coder → Tester → Reviewer")
    results = loop.run_pipeline(task_id)

    for result in results:
        ui.title(f"轮次 {result.task_id} · {'通过' if result.ok else '未完成'}")
        ui.kv("摘要", result.summary[:200])
        ui.kv("消耗", f"轮次 {result.rounds_used} / token {result.tokens_used}")
        if result.aborted:
            ui.abort_report(result.aborted)

    ui.title("收尾")
    print(f"  {loop.guard.report()}")
    print(f"  进度已写入: {loop.progress_path}")
    return 0 if all(r.ok for r in results) else 1


def cmd_resume(task_id: str | None) -> int:
    """续跑一个因撞上限而停下的任务（人工显式发起）。"""
    try:
        loop = _load_loop()
    except RuntimeError as exc:
        ui.fail(str(exc))
        return 1

    # 先把候选列出来，让用户知道在续什么、已经花了多少
    candidates = loop.tasks.resumable()
    if not candidates:
        ui.warn("没有可续跑的任务。只有因 token / 轮次 / 单轮步数上限而停的才可续；"
                "验收失败的任务需要改实现或改任务，再给额度只会重复烧钱。")
        return 1

    ui.title("可续跑的任务")
    for task in candidates:
        ui.kv(task.id, f"[{task.status}] {task.title}")
        ui.kv("  上次停止", f"{task.last_abort}（累计 {task.spent_tokens} token，"
                            f"已续跑 {task.resume_count} 次）")

    ui.title("续跑")
    result = loop.resume(task_id)

    ui.kv("摘要", result.summary[:200])
    ui.kv("消耗", f"轮次 {result.rounds_used} / token {result.tokens_used}")
    if result.aborted:
        ui.abort_report(result.aborted)

    ui.title("收尾")
    print(f"  {loop.guard.report()}")
    print(f"  进度已写入: {loop.progress_path}")
    return 0 if result.ok else 1


def cmd_run(description: str | None, run_all: bool, profile: str = "code") -> int:
    """新增任务（若给了描述）并执行。"""
    try:
        loop = _load_loop()
    except RuntimeError as exc:
        ui.fail(str(exc))
        return 1

    if description:
        store = loop.tasks
        task = Task(id=_next_task_id(store), title=description,
                    acceptance=default_acceptance(profile),
                    profile="" if profile == "code" else profile)
        store.add(task)
        ui.ok(f"已新建任务 {task.id} [{profile}]: {task.title}")
        if profile == "code":
            ui.warn("默认验收命令为 pytest，请在开工前补充真实的 assert_points")
        else:
            ui.warn(f"{profile} 场景默认走文字 lint + LLM 评审；"
                    "建议补齐 assert_points 以便评委有明确标准")

    ui.title("开始执行")
    results = loop.run_until_done() if run_all else [loop.run_next()]

    for result in results:
        ui.title(f"任务 {result.task_id} · {'通过' if result.ok else '未完成'}")
        ui.kv("摘要", result.summary[:200])
        ui.kv("消耗", f"轮次 {result.rounds_used} / token {result.tokens_used}")
        if result.aborted:
            ui.abort_report(result.aborted)
        elif not result.ok and result.verify_output:
            print(f"\n{result.verify_output[:1200]}")

    ui.title("收尾")
    print(f"  {loop.guard.report()}")
    print(f"  {loop.maybe_commit('forgehand: 自动提交一轮结果')}")
    print(f"  进度已写入: {loop.progress_path}")
    return 0 if all(r.ok for r in results) else 2


def get_version() -> str:
    """版本号单一真源。

    为什么不让这里硬编码：版本号同时存在于 pyproject.toml 和本文件的显示逻辑里，
    改一处忘另一处就会对外报错版本 —— 这正是本项目一直在防的那类"漂移"。

    读取顺序：源码树的 pyproject.toml（本地优先，改了立刻生效）
              → 代码里的 __version__（exe 里没有 pyproject）
              → 已安装元数据（打包安装场景）→ "unknown"。
    """
    import re

    try:
        text = (runtime_mod.resource_path("pyproject.toml")).read_text(
            encoding="utf-8")
        match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
        if match:
            return match.group(1)
    except OSError:
        pass

    from . import __version__ as code_version

    return code_version or "unknown"

def sandbox_backend_label() -> str:
    """用一行话说清当前沙箱实际生效到哪一档。

    Windows 上 Job Object 是否可用要试创建才知道，所以这里实测一次，
    而不是按平台猜 —— 猜出来的"完整"是最坏的假象。
    """
    from .core import sandbox, winjob

    if sandbox.limits_available():
        return "rlimit 完整（CPU / 内存 / 进程数 / 文件大小 全生效）"
    if sandbox.IS_WINDOWS:
        if winjob.available():
            return "Job Object 完整（CPU 时间 / 内存 / 活跃进程数 生效）"
        return "降级（仅超时与输出截断；Job Object 不可用）"
    return "不支持该平台"


def validate_args(args: argparse.Namespace) -> str | None:
    """参数守卫：返回错误说明，None 表示通过。

    存在的理由：--set-key 改成开关型后，旧写法 `--set-key sk-xxx` 不再报错，
    argparse 会把 sk-xxx 当成位置参数 description，随后被 set_key 分支抢先返回 ——
    Key 不会被写入，但用户以为写进去了。静默失败比报错更危险，这里显式拦住。
    """
    if args.set_key and args.description:
        return ("--set-key 不接受命令行参数（会泄露到 shell history 与进程列表）。\n"
                "        请改用: echo '<Key>' | python -m src.main --set-key")
    if getattr(args, "profile", None) and not args.description:
        return ("--profile 只能与任务描述一起使用（它决定**新建**任务属于哪个场景）。\n"
                "        已有任务请改 .harness/tasks.json 里的 profile 字段")
    if args.cost and (args.run or args.all or args.pipeline):
        return "--cost 只看账，不能与执行类参数同时使用"
    busy = (args.run or args.all or args.description or args.pipeline
            or args.resume is not None or args.set_key or args.init
            or args.status or getattr(args, "read_project", None)
            or args.logs or args.cost or args.version
            or getattr(args, "holes", False))
    if getattr(args, "serve", None) is not None and busy:
        return "--serve 是独立的日志面板，不能与执行 / 查询类参数同时使用"
    if getattr(args, "ui", None) is not None and (
            busy or getattr(args, "serve", None) is not None):
        return "--ui 是独立工作台，不能与执行 / 查询类参数同时使用"
    return _validate_control(args)


def _validate_control(args: argparse.Namespace) -> str | None:
    """运行中控制信号的互斥检查（从 validate_args 拆出，保持片段可读）。"""
    instruct = getattr(args, "instruct", None)
    if instruct is not None and not str(instruct).strip():
        return "--instruct 的补充指令不能为空"
    control_actions = sum(bool(getattr(args, name, False)) for name in
                          ("pause", "resume_run", "instruct"))
    if control_actions > 1:
        return "--pause / --continue / --instruct 一次只能发一个"
    if control_actions:
        if (args.run or args.all or args.description or args.pipeline
                or args.resume is not None or args.set_key or args.init
                or args.status or args.read_project or args.logs or args.cost):
            return ("--pause / --continue / --instruct 是运行中控制信号，"
                    "不能与执行 / 查询类参数同时使用")
    if getattr(args, "window", None) and getattr(args, "ui", None) is None:
        return "--window 只能与 --ui 一起用（它决定工作台窗口形态）"
    if getattr(args, "read_project", None) and (args.run or args.all or args.description
                                                or args.pipeline
                                                or args.resume is not None):
        return "--read-project 只读，不能与执行 / 新建任务类参数同时使用"
    if args.set_key and (args.run or args.all):
        return "--set-key 不能与 --run / --all 同时使用"
    if args.pipeline and (args.run or args.all or args.description or args.resume is not None):
        return "--pipeline 不能与 --run / --all / --resume / 新建任务混用"
    if args.resume is not None and (args.run or args.all or args.description):
        return "--resume 不能与 --run / --all / 新建任务同时使用（续跑是单独一步）"
    return None
def apply_config_upgrades() -> None:
    """启动时把过期的旧配置升到当前默认。
    为什么必须在启动时做：改 DEFAULT_CONFIG 对已存在的 config.json 无效 ——
    加载时是 config.json 覆盖默认值。真实发生过：默认值提到 500K，
    用户本地仍是旧值，任务撞墙时报"上限 50000"，
    无论看代码还是看文档都对不上，极难排查。
    """
    try:
        changed = cfgmod.upgrade_config()
        added = cfgmod.fill_missing_defaults()
    except (OSError, ValueError) as exc:
        ui.warn(f"配置检查失败（不影响启动）: {exc}")
        return
    for item in changed:
        ui.warn(f"配置已更新: {item}")
    if added:
        ui.ok(f"配置已补齐 {len(added)} 个新增默认项（已有值未改动）")
def _configure_stdio() -> None:
    """终端编码兜底：GBK 控制台遇到 ¥ / ≈ 等字符不能把程序打崩。
    Windows 默认用 GBK 写 stdout；金额符号 `¥` 不在 GBK 里会抛
    UnicodeEncodeError。止损报告本来是给用户看原因的，不能反过来
    变成第二个异常。reconfigure 失败（如 pytest 捕获流）就保持原样。
    重定向到文件 / 管道时统一写 UTF-8：exe 里 PyInstaller 会把
    PYTHONUTF8 的 UTF-8 模式关掉，输出会退回 GBK —— 日志、CI 抓到的
    就是乱码。控制台（isatty）仍用系统编码，保证中文在 cmd 里正常显示。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            is_tty = bool(getattr(stream, "isatty", lambda: False)())
        except (OSError, ValueError):
            is_tty = True
        try:
            if not is_tty:
                reconfigure(encoding="utf-8", errors="replace")
            else:
                reconfigure(errors="replace")
        except (OSError, ValueError, LookupError):
            try:
                reconfigure(errors="replace")
            except (OSError, ValueError):
                pass
def main() -> int:
    global VERBOSE
    """参数解析与分发。未知异常打印完整 traceback，不做静默兜底。"""
    # 窗口版 exe 没有自己的控制台：先尝试接管父控制台（从 cmd 启动时
    # 输出仍回到那个窗口），接不上再把 stdout/stderr 接到 app.log。
    runtime_mod.attach_console()
    hidden = runtime_mod.hide_console_if_owned()
    runtime_mod.ensure_stdout()
    if hidden:
        # 双击启动：终端窗口已藏起来，输出改写到 app.log，崩溃信息可查。
        runtime_mod.redirect_streams()
    _configure_stdio()
    if (ROOT / "config.json").is_file():
        apply_config_upgrades()
    # 打包版跑验收命令要用本机 Python：把配置里的显式路径交给 runtime，
    # 后面的沙箱命令解析会用它替换 argv[0] 的 python。
    try:
        _cfg = cfgmod.load_config()
        runtime_mod.configure_python((_cfg.get("runtime") or {}).get("python", ""))
    except (OSError, ValueError):
        pass
    parser = argparse.ArgumentParser(
        prog="forgehand", description="Forgehand（锻匠）· 本地优先的多智能体编程工坊")
    parser.add_argument("description", nargs="?", help="要做的任务描述")
    parser.add_argument("--init", action="store_true", help="初始化配置与 .harness 文件")
    parser.add_argument("--set-key", action="store_true",
                        help="保存 DeepSeek API Key（从 stdin 读取，不接受命令行参数）")
    parser.add_argument("--status", action="store_true", help="查看任务状态")
    parser.add_argument("--read-project", "--rp", nargs="?", const=".",
                        metavar="PATH",
                        help="只读打印项目概览（目录 / 关键文件 / 符号）；"
                             "省略 PATH 时读当前目录")
    parser.add_argument("--run", action="store_true", help="执行下一个待办任务")
    parser.add_argument("--profile", choices=profilemod.profile_names(),
                        help="新建任务的场景：code / research / writing"
                             "（默认 code；仅与任务描述或 --run 一起用）")
    parser.add_argument("--quiet", action="store_true",
                        help="不展示执行过程，只给最终结果（适合脚本调用）")
    parser.add_argument("--cost", action="store_true",
                        help="打印上次运行的成本明细（命中率、每百万单价、花费）")
    parser.add_argument("--holes", action="store_true",
                        help="打印固定小洞清单（逐条核对哪些例外是开着的）")
    parser.add_argument("--logs", action="store_true",
                        help="生成运行日志的可视化时间线（单文件 HTML，双击即看）")
    parser.add_argument("--serve", nargs="?", const=8765, type=int, metavar="PORT",
                        help="启动本地实时日志面板（默认 http://127.0.0.1:8765）")
    parser.add_argument("--ui", nargs="?", const=8787, type=int, metavar="PORT",
                        help="启动本地 Web 工作台（文件编辑 + 任务 + 日志，默认 8787）")
    parser.add_argument("--window", choices=("auto", "webview", "app", "browser"),
                        help="工作台窗口形态：auto / webview（WebView2，推荐）/ "
                             "app（Edge --app）/ browser")
    parser.add_argument("--project", metavar="PATH",
                        help="UI / 任务直接打开一个已有项目目录（不复制到 .worktrees）")
    parser.add_argument("--pipeline", metavar="TASK_ID",
                        help="串行编排执行：Planner 拆任务后依次跑 Coder/Tester/Reviewer")
    parser.add_argument("--resume", nargs="?", const="", metavar="TASK_ID",
                        help="续跑因撞上限而停的任务（人工发起，不给 ID 则取第一个）")
    parser.add_argument("--all", action="store_true", help="连续推进直到阻塞或完成")
    parser.add_argument("--pause", action="store_true",
                        help="给正在运行的任务发暂停信号（在另一个终端执行）")
    parser.add_argument("--continue", dest="resume_run", action="store_true",
                        help="解除暂停，让正在运行的任务继续")
    parser.add_argument("--instruct", metavar="TEXT",
                        help="给正在运行的任务追加一句补充指令（下一步生效）")
    parser.add_argument("--version", action="store_true", help="打印版本与平台信息")
    parser.add_argument("--menu", action="store_true",
                        help="进终端菜单（默认不带参数直接打开工作台窗口）")
    parser.add_argument("--diagnose", action="store_true",
                        help="把环境自检写成 diagnose.txt 并打印（启动不了时用）")
    parser.add_argument("--capabilities", action="store_true",
                        help="打印当前能力清单（模型/工具/限额/语言/插件，JSON）")
    parser.add_argument("--open", metavar="PATH",
                        help="用工作台打开文件或目录（右键菜单用）")
    args = parser.parse_args()
    VERBOSE = not args.quiet
    guard_error = validate_args(args)
    if guard_error:
        ui.fail(guard_error)
        return 2
    # 第一次交互运行时自动补配置与 .harness；不再强制先跑 --init。
    if not (args.version or args.read_project):
        ensure_first_run()
    try:
        if getattr(args, "diagnose", False):
            return cmd_diagnose()
        if getattr(args, "capabilities", False):
            import json
            from .harness import capabilities
            print(json.dumps(capabilities.build(runtime_mod.app_root(),
                                                cfgmod.load_config()),
                             ensure_ascii=False, indent=2))
            return 0
        if args.version:
            from .core import desktop
            ui.kv("版本", f"{get_version()} (P3 阶段)")
            ui.kv("运行形态", "exe（打包）" if runtime_mod.is_frozen() else "源码")
            ui.kv("根目录", str(runtime_mod.app_root()))
            ui.kv("平台", sys.platform)
            ui.kv("沙箱", sandbox_backend_label())
            info = desktop.describe(str((cfgmod.load_config().get("ui") or {})
                                        .get("window", "auto")))
            ui.kv("独立窗口", str(info["backend"]))
            ui.kv("验收用 Python", runtime_mod.python_executable() or "（未找到）")
            return 0
        if args.init:
            return cmd_init()
        if args.set_key:
            return cmd_set_key()
        if args.status:
            return cmd_status()
        if args.read_project:
            return cmd_read_project(args.read_project)
        if args.logs:
            return cmd_logs()
        if args.serve is not None:
            return cmd_serve(args.serve)
        if args.open:
            target = Path(args.open).expanduser().resolve()
            project = target if target.is_dir() else target.parent
            return cmd_ui(8787, str(project), getattr(args, "window", "") or "")
        if args.ui is not None:
            return cmd_ui(args.ui, args.project, getattr(args, "window", "") or "")
        if args.cost:
            return cmd_cost()
        if getattr(args, "holes", False):
            return cmd_holes()
        if args.pause or args.resume_run or args.instruct:
            return cmd_control(pause=args.pause, resume=args.resume_run,
                               instruct=args.instruct)
        if args.pipeline:
            return cmd_pipeline(args.pipeline)
        if _is_bare_invocation(args):
            # GUI 优先：不带任何参数直接进工作台窗口，不再停在终端菜单。
            # 想要终端菜单用 `--menu`。
            return cmd_ui()
        if getattr(args, "menu", False):
            from .ui.menu import run_menu
            return run_menu()
        if args.resume is not None:
            return cmd_resume(args.resume or None)
        if args.run or args.all or args.description:
            return cmd_run(args.description, args.all, args.profile or "code")
        parser.print_help()
        return 0
    except BudgetExceeded as exc:
        ui.abort_report(exc.payload)
        return 3
    except LLMError as exc:
        ui.fail(f"模型调用失败（HTTP {exc.status}）: {exc}")
        return 4
    except sandbox.SandboxError as exc:
        ui.fail(f"沙箱拒绝: {exc}")
        return 5
    except KeyboardInterrupt:
        ui.warn("用户中断")
        return 130
    except Exception:
        print("\n未捕获异常，完整 traceback 如下：", file=sys.stderr)
        traceback.print_exc()
        return 1
if __name__ == "__main__":
    sys.exit(main())
