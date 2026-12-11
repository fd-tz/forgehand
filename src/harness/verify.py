"""验收命令的排序与解析。

从 loop.py 拆出来：它俩都是纯函数（不碰状态、不碰模型），
单独放出来既好测，也能让 loop.py 回到行数上限内。
"""
from __future__ import annotations

import os
import re
import shlex

# lint 类命令：用词边界匹配，别把 tests/test_lint.py 这种 pytest 目标
# 误当成"快命令"排到最前面。
FAST_COMMAND_RE = re.compile(r"\b(ruff|flake8|mypy|pylint)\b")


def order(commands: list[str]) -> list[str]:
    """把快的检查排到前面：ruff/lint 类先跑，pytest 类后跑。

    为什么：ruff 通常 1 秒出结果，pytest 可能几十秒。
    先跑 ruff 的话格式/未使用变量这类问题几秒就暴露，
    不用等一整套测试跑完才知道白跑了 —— 而这都是要花 token 的。
    只做稳定重排（lint 类提前），不改变其余命令的相对顺序。
    """
    fast = [c for c in commands if FAST_COMMAND_RE.search(c)]
    rest = [c for c in commands if c not in fast]
    return fast + rest


def _strip_wrapping_quotes(token: str) -> str:
    """去掉 Windows 分支下 shlex 保留的外层引号。

    posix=False 时，`-k "not slow"` 会得到 `'"not slow"'`（引号还在）——
    pytest 会把引号当成参数内容，结果一个用例都匹配不到。
    """
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        return token[1:-1]
    return token


# POSIX 风格的环境变量前缀：`SDL_VIDEODRIVER=dummy python ...`。
# 只认合法的变量名，避免把 `C:\python.exe` 这类路径误当成赋值。
ENV_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.DOTALL)


def _split(command: str) -> list[str]:
    """按平台规则把命令字符串切成 token（不处理环境变量前缀）。"""
    parts = shlex.split(command, posix=(os.name != "nt"))
    if os.name == "nt":
        parts = [_strip_wrapping_quotes(p) for p in parts]
    return parts


def split_env(command: str) -> tuple[dict[str, str], list[str]]:
    r"""拆出命令前的 `KEY=VALUE` 环境变量前缀，返回 (env, argv)。

    为什么必须支持：模型（尤其按 POSIX 习惯生成的验收命令）会写
    `SDL_VIDEODRIVER=dummy python -c "..."`。如果直接把整串交给 shlex，
    第一项会变成 `SDL_VIDEODRIVER=dummy`，subprocess 把它当成可执行文件，
    于是报 `命令不存在: SDL_VIDEODRIVER=dummy` —— 真正要跑的命令根本没启动。
    Windows 的 cmd 没有 `VAR=x cmd` 语法，所以这里由我们自己解析，
    再把 env 显式传给子进程，两个平台行为一致。

    前缀只从**开头**连续提取；命令中间出现的 `KEY=VALUE` 是普通参数
    （例如 `python -c "..." KEY=VALUE`），不能当环境变量吃掉。
    """
    parts = _split(command)
    env: dict[str, str] = {}
    while parts:
        match = ENV_ASSIGN_RE.match(parts[0])
        if not match:
            break
        env[match.group(1)] = _strip_wrapping_quotes(match.group(2))
        parts.pop(0)
    return env, parts


def argv(command: str) -> list[str]:
    """把命令字符串拆成 argv（不含环境变量前缀）。

    用 shlex 而不是 str.split：split 会把带引号的参数拆碎，
    例如 -k "not slow" 会变成 3 个错参数，pytest 直接报错。
    Windows 上 posix=False，否则会把反斜杠路径吃掉；但该分支会保留外层引号，
    所以再手工去掉一层。

    环境变量前缀由 split_env 处理；这里一并剥掉，避免调用方把它
    当成可执行文件名。需要保留 env 的调用方应改用 split_env。
    """
    return split_env(command)[1]


# 固定命令表：剥掉 VAR=val 前缀后，argv[0] 仍要在这里查一遍。
# 不加这一条的话，`SDL_VIDEODRIVER=python rm -rf ...` 这种拼接能把
# 环境变量值变成命令入口 —— 前缀解析就成了"帮你把恶意命令洗干净"。
ALLOWED_PROGRAMS = frozenset({
    "python", "python3", "py", "pytest", "ruff", "py_compile", "echo",
    "true", "false",
})


def program_name(token: str) -> str:
    """取可执行文件名（去目录、去 .exe、小写），用于查命令表。"""
    name = str(token or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def check_program(parts: list[str], had_env: bool = False) -> str | None:
    """argv[0] 必须在固定命令表内；planner 不能把 powershell 等写进验收。"""
    if not parts:
        return "命令为空（只给了环境变量前缀）"
    name = program_name(parts[0])
    if name not in ALLOWED_PROGRAMS:
        return (f"命令不存在或不允许：argv[0]={parts[0]!r} 不在固定命令表里。"
                f"环境变量值只进 env，不能当命令入口；"
                f"允许的命令：{'、'.join(sorted(ALLOWED_PROGRAMS))}")
    return None


def is_inline_python(parts: list[str]) -> bool:
    """是否是 `python -c ...`（参数完全由模型生成，最大的那个洞）。"""
    if len(parts) < 2:
        return False
    if program_name(parts[0]) not in ("python", "python3", "py"):
        return False
    return any(str(item).strip() == "-c" for item in parts[1:3])


ALLOWED_PY_MODULES = frozenset({"pytest", "py_compile"})


def check_python_args(parts: list[str]) -> str | None:
    """拦截 python -m pip / -m http.server 等危险模块。

    -c 由 PY_INLINE 洞控制；这里额外管住 -m 模块，避免验收命令
    借标准库启动包管理器或 HTTP 服务。
    """
    if not parts or program_name(parts[0]) not in ("python", "python3", "py"):
        return None
    for index, item in enumerate(parts[1:], start=1):
        if str(item) != "-m":
            continue
        module = str(parts[index + 1]) if index + 1 < len(parts) else ""
        if module not in ALLOWED_PY_MODULES:
            return (f"不允许的 Python 模块：-m {module or '（空）'}；"
                    f"只允许 {', '.join(sorted(ALLOWED_PY_MODULES))}")
    return None


# 只加真正能提速的参数。**不要加 `-p no:cacheprovider`**：
# `--lf` 正是由 cacheprovider 插件提供的，禁用插件后 pytest 会直接
# 报 `unrecognized arguments: --lf`，导致所有任务验收失败（实测确认）。
# 不加 --lf：只跑上次失败用例会把回归测试漏掉，造成假绿。
FAST_PYTEST_FLAGS = ["-x", "--no-header", "-q"]


def speed_up_pytest(command: str) -> str:
    """给 pytest 命令加速：先失败就停、只跑上次失败的、不要表头。

    -x        首次失败就停（不用等全套跑完才知道挂了）
    --lf      只跑上次失败的（迭代场景下绝大多数时间只跟一两个用例有关）
    --no-header   少输出

    每次验收省 2~10 秒，而验收在循环里会跑很多次。
    只处理"确实是 pytest"且用户没自己带这些参数的命令，不擅自改语义。
    """
    if "pytest" not in command:
        return command
    parts = command.split()
    if any(f in parts for f in ("-x", "--lf", "--maxfail", "-k")):
        return command
    # 用户已经带了 -q 就别再加一个（重复参数虽无害但看起来很怪）
    add = [f for f in FAST_PYTEST_FLAGS if f not in parts]
    return command + (" " + " ".join(add) if add else "")
