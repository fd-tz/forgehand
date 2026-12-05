"""语言档案（v1.7）：加第二门语言是加一条数据，不是改引擎。

为什么单独成模块：
    Python 先闭环，之后照抄第二份即可 —— 上色 grammar、本地诊断命令、
    病历单锚点、验收命令、无头环境变量、允许的小洞，全是**配置**，
    不该散落在 loop.py 的分支里。这与 TOOL_KINDS / HOLES 是同一套
    「注册表字段」思路：L0 不为单一场景加分枝。

边界（别把这里写成"内置编译环境"）：
    lsp / 编译器属于发行包与本机已装检测，不是沙箱权限；
    这里只登记"有哪些、怎么调"，不负责安装，也不让 Agent 自己装。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class LanguageProfile:
    """一门语言在 harness 里的全部差异。"""
    id: str
    extensions: tuple[str, ...]
    highlight: str
    diagnostics: tuple[str, ...]
    error_anchors: tuple[str, ...]
    run: tuple[str, ...]
    headless_env: dict[str, str] = field(default_factory=dict)
    holes: tuple[str, ...] = ()
    lsp: str = ""          # 已装才启用，固定绝对路径，不入 PATH
    # v1.8 §9：补全要的差异（触发字符 / 停止符 / 输出上限 / 停顿阈值）。
    completion: dict[str, object] = field(default_factory=dict)


PYTHON = LanguageProfile(
    id="python",
    extensions=(".py",),
    highlight="monaco-python",
    diagnostics=("ast.parse", "ruff check --select F401,F841,E722", "py_compile"),
    error_anchors=("AssertionError", "FAILED", "E ", "Traceback", "SyntaxError"),
    run=("python -m pytest", "python -c", "python -m py_compile"),
    headless_env={"SDL_VIDEODRIVER": "dummy"},
    holes=("ASSETS_WRITE", "ENV_PREFIX", "EXT_RETRIEVE", "PY_INLINE"),
    lsp="",   # 固定绝对路径、已装才启用；不让 Agent 安装
    completion={
        # 补全的三层：词法（Monaco 自带）→ 成员（LSP）→ AI 续写（灰字）。
        # 这里只登记 AI 那层的硬约束，默认关闭（见 holes.INLINE_COMPLETION）。
        "trigger_chars": [".", ":", "(", "=", " "],
        "stop": ["\n\n", "\ndef ", "\nclass "],
        "max_tokens": 96,
        "debounce_ms": 400,
        "context_chars": 2000,
    },
)

PROFILES: dict[str, LanguageProfile] = {PYTHON.id: PYTHON}


def get(language: str = "python") -> LanguageProfile:
    """按 id 取档案；未知语言退回 Python（当前唯一闭环）。"""
    return PROFILES.get((language or "python").lower(), PYTHON)


def for_path(path: str | Path) -> LanguageProfile | None:
    """按扩展名找档案；不认识返回 None（不猜）。"""
    suffix = Path(str(path)).suffix.lower()
    for profile in PROFILES.values():
        if suffix in profile.extensions:
            return profile
    return None


def describe() -> list[dict[str, object]]:
    """给自检 / 文档用的表格数据。"""
    return [{
        "id": item.id,
        "extensions": list(item.extensions),
        "diagnostics": list(item.diagnostics),
        "error_anchors": list(item.error_anchors),
        "holes": list(item.holes),
        "completion": dict(item.completion),
    } for item in PROFILES.values()]
