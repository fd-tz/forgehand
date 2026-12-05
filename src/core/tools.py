"""工具注册表与执行层。

模型只输出结构化 JSON 指令；这里决定"执不执行、怎么执行"。
写权限由工具层硬拦截，不靠 system prompt 自觉（v2.1 · A4）。
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from . import cache, code_search, holes, ignore, mcp, memory, project_reader, sandbox, web
from .cache import Externalized, ResultCache
from .guard import BudgetGuard
from .instrument import effective_write

# 写权限表：P0 是单 Agent，必须能写 src/ 与 tests/；
# P1 引入分角色后，Coder 不得写 tests/（防止改测试让红灯变绿）。
WRITE_PERMISSION: dict[str, list[str]] = {
    # assets/ 只放素材（图片 / 模型 / 音效），不放可执行逻辑；这是 C-02 的最小切口。
    "single": ["*"],
    "Planner": [],
    "Coder": ["*"],
    "Tester": ["tests/"],
    "Reviewer": [],
}

# 工具动作分类（v1.3 R1）：按语义分，不按工具名/路径/内容。
# 放在注册表旁边而不是 loop.py：新场景注册工具时自带类别，L0 不用改。
KIND_READ = "READ"
KIND_WRITE = "WRITE"
KIND_VERIFY = "VERIFY"
KIND_FINISH = "FINISH"
KIND_PLAN = "PLAN"
KIND_CLEAN = "CLEAN"

TOOL_KINDS: dict[str, str] = {
    "read_file": KIND_READ,
    "read_project": KIND_READ,
    "search_project": KIND_READ,
    "read_round": KIND_READ,
    "read_chunks": KIND_READ,
    "list_files": KIND_READ,
    "web_search": KIND_READ,
    "web_fetch": KIND_READ,
    "mcp_call": KIND_READ,
    "write_file": KIND_WRITE,
    "apply_patch": KIND_WRITE,
    "delete_file": KIND_CLEAN,
    "run_tests": KIND_VERIFY,
    "finish": KIND_FINISH,
    "propose_subtasks": KIND_PLAN,
}


def classify(tool_name: str) -> str:
    """纯函数：工具名 → 动作类别。

    未知工具按 READ 处理：它最不可能产生副作用。真正调用未知工具时
    execute_tool 会拒绝，不需要分类层再抛一次。
    """
    return TOOL_KINDS.get(tool_name, KIND_READ)


# 结构化意图（CHG-29）：跟着**已有**这次调用一起返回，不额外发请求。
# 它只解释"要做什么、为什么"，裁决仍在代码侧 —— 洞清单、状态机、
# 验收退出码都不看它，所以模型没法靠自我声明越界。
INTENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": ("这次调用要做什么、为什么（可选）。只作说明，"
                    "不改变权限判定；权限由代码侧的固定小洞清单决定。"),
    "properties": {
        "target": {"type": "string", "description": "要动的目标（文件 / 命令）"},
        "reason": {"type": "string", "description": "为什么现在要做这一步"},
        "change": {"type": "string", "description": "打算改什么"},
        "expected_effect": {"type": "string", "description": "预期副作用"},
    },
    "required": [],
}

TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取工作区内的文件内容（可给 start/end 行范围；长文件会切块）",
            "parameters": {"type": "object",
                           "properties": {"path": {"type": "string"},
                                          "start": {"type": "integer",
                                                    "description": "起始行（从 1 开始，可选）"},
                                          "end": {"type": "integer",
                                                  "description": "结束行（含，可选）"}},
                           "required": ["path"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "写入文件（仅限本角色允许的目录）",
            "parameters": {"type": "object",
                           "properties": {"path": {"type": "string"},
                                          "content": {"type": "string"},
                                          "expected_version": {"type": "string",
                                                               "description": "可选：读到的版本号；不一致则拒绝并返回最新版本"},
                                          "intent": INTENT_SCHEMA},
                           "required": ["path", "content"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apply_patch",
            "description": ("按 old_string → new_string 局部修改文件。"
                            "改几行就传几行，不要重写整个文件。"
                            "old_string 必须在文件中唯一，否则会要求你补更多上下文。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对路径"},
                    "old_string": {"type": "string",
                                   "description": "要被替换的原文，需在文件中唯一"},
                    "new_string": {"type": "string", "description": "替换后的内容"},
                    "expected_version": {"type": "string",
                                        "description": "可选：读到的版本号；不一致则拒绝并返回最新版本"},
                    "intent": INTENT_SCHEMA,
                },
                "required": ["path", "old_string", "new_string"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_round",
            "description": "按轮次回读记忆：只取那一轮的段序列 / 写入 / 报错，不重读整段历史",
            "parameters": {"type": "object",
                           "properties": {
                               "round": {"type": "integer",
                                         "description": "轮次号（views/rounds.jsonl 里的 round）"},
                               "task_id": {"type": "string",
                                           "description": "默认当前任务"},
                           },
                           "required": ["round"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_chunks",
            "description": "按 chunk_id 取回长文件的某一块（整文件太大时的按需回读）",
            "parameters": {"type": "object",
                           "properties": {"chunk_id": {"type": "string"}},
                           "required": ["chunk_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "删除工作区内的单个文件（不能删目录；用于清理临时/调试产物）",
            "parameters": {"type": "object",
                           "properties": {"path": {"type": "string"}},
                           "required": ["path"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "列出工作区内的文件（不含 .git 与缓存目录）",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_tests",
            "description": "在沙箱内运行 pytest，返回压缩后的失败信息",
            "parameters": {"type": "object",
                           "properties": {"target": {"type": "string"},
                                          "intent": INTENT_SCHEMA},
                           "required": ["target"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "联网搜索网页，返回标题/链接/摘要（按次计费，不消耗 token）",
            "parameters": {"type": "object",
                           "properties": {"query": {"type": "string"},
                                          "count": {"type": "integer"},
                                          "need_content": {"type": "boolean"}},
                           "required": ["query"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "抓取单个网页正文（按次计费；正文会被外置并加注入防护包裹）",
            "parameters": {"type": "object",
                           "properties": {"url": {"type": "string"}},
                           "required": ["url"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mcp_call",
            "description": ("调用 config.mcp 中配置的本地 MCP server 工具。"
                            "只能使用已配置的 server 与 tool，不能传命令。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "server": {"type": "string"},
                    "tool": {"type": "string"},
                    "arguments": {"type": "object"},
                },
                "required": ["server", "tool"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "声明本轮任务完成并给出结论",
            "parameters": {"type": "object",
                           "properties": {"summary": {"type": "string"}},
                           "required": ["summary"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_subtasks",
            "description": "（仅 Planner）把当前大任务拆成可独立验收的子任务，"
                           "按 Coder → Tester → Reviewer 的顺序串行排列",
            "parameters": {
                "type": "object",
                "properties": {
                    "subtasks": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string", "description": "子任务标题"},
                                "assignee": {"type": "string",
                                             "enum": ["Coder", "Tester", "Reviewer"]},
                                "acceptance": {
                                    "type": "object",
                                    "properties": {
                                        "commands": {"type": "array",
                                                     "items": {"type": "string"}},
                                        "assert_points": {"type": "array",
                                                          "items": {"type": "string"}},
                                    },
                                    "required": ["commands"],
                                },
                                "depends_on": {"type": "array",
                                               "items": {"type": "string"}},
                            },
                            "required": ["title", "assignee", "acceptance"],
                        },
                    },
                },
                "required": ["subtasks"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_project",
            "description": "在项目里按关键词/符号定位代码，返回 文件:行:内容；大项目先搜再读，避免整包读取",
            "parameters": {"type": "object",
                           "properties": {
                               "query": {"type": "string", "description": "关键词或符号名"},
                               "path": {"type": "string", "description": "限定子目录，默认 ."},
                               "glob": {"type": "string", "description": "文件名过滤，如 *.py"},
                               "max_results": {"type": "integer", "description": "最多条数，默认 20"},
                           },
                           "required": ["query"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_project",
            "description": "一次读取项目全貌：目录、文件大小、关键文件开头、"
                           "Python 符号（只读，不执行）",
            "parameters": {"type": "object",
                           "properties": {
                               "path": {"type": "string",
                                        "description": "相对工作区的目录，默认 ."},
                               "max_chars": {"type": "integer",
                                             "description": "概览字符上限，默认 5000"},
                           },
                           "required": []},
        },
    },
]

# 按角色裁剪工具表：模型能选的动作越少越不容易跑偏。
# 未登记的角色（如 single）给全量，保证 P0 行为不变。
ROLE_TOOLS: dict[str, set[str]] = {
    "Planner": {"list_files", "read_file", "read_project", "search_project", "read_round",
                "read_chunks", "web_search", "web_fetch",
                "propose_subtasks", "finish"},
    "Coder": {"list_files", "read_file", "read_project", "search_project", "read_round",
              "read_chunks", "write_file", "apply_patch",
              "delete_file", "run_tests", "web_search", "web_fetch",
              "mcp_call", "finish"},
    "Tester": {"list_files", "read_file", "read_project", "search_project", "read_round",
               "read_chunks", "write_file", "apply_patch",
               "delete_file", "run_tests", "finish"},
    "Reviewer": {"list_files", "read_file", "read_project", "search_project", "read_round",
                 "read_chunks", "run_tests", "finish"},
    # single 此前拿全量（含只有 Planner 能用的 propose_subtasks），
    # 调了必然报错；现在与角色表一视同仁。
    "single": {"list_files", "read_file", "read_project", "search_project", "read_round",
               "read_chunks", "write_file", "apply_patch",
               "delete_file", "run_tests", "mcp_call", "finish"},
}

WEB_TOOLS = {"web_search", "web_fetch"}

# ==================== 工具注册表：核心 + 场景插件 ====================
# 此前所有工具都塞在同一个 TOOLS 列表里，加一个"写作/调研"场景就得改
# 核心表，场景之间也会互相看见对方的工具。拆成两层：
#   CORE：任何场景都可能用到的基础动作（读/写/改/列/跑测试/收尾/拆任务）
#   WEB ：联网插件，按 web.enabled 开关
#   SCENARIO_TOOL_PLUGINS：场景声明自己需要的工具集合，只做**收窄**。
CORE_TOOL_NAMES = frozenset({
    "read_file", "read_project", "search_project", "read_round", "read_chunks",
    "write_file", "apply_patch", "delete_file",
    "list_files", "run_tests", "mcp_call", "finish", "propose_subtasks",
})
SCENARIO_TOOL_PLUGINS: dict[str, frozenset[str]] = {
    # code 保持原行为：核心 + 联网，再由角色表裁剪
    "code": CORE_TOOL_NAMES | WEB_TOOLS,
    # 调研：只读 + 联网 + 收尾/拆任务，明确不给写代码与跑测试
    "research": frozenset({
        "read_file", "read_project", "list_files", "web_search", "web_fetch",
        "finish", "propose_subtasks",
    }),
    # 写作：读 + 写 + 局部改 + 收尾/拆任务，不需要跑测试和联网
    "writing": frozenset({
        "read_file", "read_project", "write_file", "apply_patch", "list_files",
        "finish", "propose_subtasks",
    }),
}

CORE_TOOLS = [t for t in TOOLS if t["function"]["name"] in CORE_TOOL_NAMES]
WEB_TOOL_SCHEMAS = [t for t in TOOLS if t["function"]["name"] in WEB_TOOLS]


def tools_for_scenario(scenario: str, role: str, web_enabled: bool = True,
                       allowed: set[str] | None = None) -> list[dict[str, Any]]:
    """按"场景插件 → 角色 → 联网开关 → profile"四层收窄工具表。

    顺序很重要：场景插件只做**交集**，不能把角色没有的工具加回来。
    这样写作场景不会看见 run_tests，调研场景不会看见 write_file，
    而 Coder 仍然不能使用只有 Planner 能用的 propose_subtasks。
    """
    names = set(ROLE_TOOLS.get(role) or ROLE_TOOLS["single"])
    if web_enabled:
        names |= WEB_TOOLS
    else:
        names -= WEB_TOOLS
    plugin = SCENARIO_TOOL_PLUGINS.get(scenario)
    if plugin is not None:
        names &= set(plugin)
    if allowed:
        names &= set(allowed)
    picked = [t for t in TOOLS if t["function"]["name"] in names]
    return picked or [t for t in TOOLS if t["function"]["name"] == "finish"]


def tools_for_role(role: str, web_enabled: bool = True,
                   allowed: set[str] | None = None) -> list[dict[str, Any]]:
    """兼容入口：不指定场景时等价于 code 场景。

    保留它是因为外部调用点与测试都按这个签名写的；新代码应优先用
    tools_for_scenario，把场景显式传进来。
    """
    return tools_for_scenario("code", role, web_enabled=web_enabled,
                              allowed=allowed)


class AlreadySized(str):
    """标记：这个结果已经处理过长度，不要再过一次外置。

    为什么需要：v0.6.0 把外置集中到 execute_tool 统一入口，
    但 tool_read_file 里"取回外置文件"这条分支返回的本来就是全文 ——
    再过一次统一外置又会生成新文件，于是
    ext-A → ext-B → ext-C …… 模型永远拿不到全文
    （实测确认：连读 5 次生成 5 个文件，始终不是全文）。

    str 子类：行为与字符串完全兼容，只是让 execute_tool 能认出"别再包一层"。
    """


class ToolError(RuntimeError):
    """工具执行被拒绝或失败。消息会原样回给模型，便于它自我修正。"""


@dataclass
class ToolContext:
    """一次任务执行所需的全部运行时上下文。"""
    workspace: Path
    role: str = "single"
    cache: ResultCache | None = None
    externalize_threshold: int = 2000
    sandbox_cfg: dict[str, Any] = field(default_factory=dict)
    audit_path: Path | None = None
    api_key: str = ""
    guard: BudgetGuard | None = None          # 按次计费护栏（联网工具必需）
    web_cfg: dict[str, Any] = field(default_factory=dict)
    # 任务库（Planner 拆子任务用）。类型写 Any 是刻意的：
    # tools.py 在 core 层，TaskStore 在 harness 层，标注真实类型会造成
    # core → harness → core 的循环导入。这里只鸭子调用 add_subtasks 等方法。
    task_store: Any = None
    task_id: str = ""                          # 当前任务 ID；子任务挂在它下面
    # 单一写者令牌：同一时刻只允许一个角色写。
    # P1 是串行执行，天然满足；但必须显式化 —— 一旦将来并行，
    # 没有这层检查就会出现两个角色同时写，写冲突极难复现和排查。
    writer: str = ""
    single_writer: bool = True
    # 本**轮**已经完整返回过内容的读缓存键。
    # 缓存本身是磁盘级、按工作区共享的；如果只看缓存命中就返回
    # "文件未变化"，下一个角色（Coder → Tester）会拿到一句标记而不是内容 ——
    # 它的全新上下文里根本没读过这个文件（实测确认）。
    # 只有本轮的重复读才值得压成标记。
    seen_reads: set[str] = field(default_factory=set)
    # 本轮外置产生的 ext-*.txt；轮末统一清理，避免跨轮无限累积（v1.3 R4）。
    task_ext_files: set[Path] = field(default_factory=set)
    # 本场景允许写入的路径前缀（来自 TaskProfile）。空表示回退到
    # 全局 WRITE_PERMISSION —— 这样老的代码任务与测试不需要迁移。
    # 没有它时，writing/research 的 docs/ 权限在 prompt 里写着，
    # 工具层却只认死的 src/ tests/，真实运行必然被拒（实测踩到）。
    allowed_write_paths: list[str] = field(default_factory=list)
    # 工作区 .agentignore；空时用默认黑名单。
    ignore_patterns: list[str] = field(default_factory=list)
    mcp_cfg: dict[str, Any] = field(default_factory=dict)
    mcp_manager: Any = None
    # 固定小洞（CHG-25）：config.holes 覆盖默认开关，hole_state 记本轮用过哪些。
    holes_cfg: dict[str, Any] = field(default_factory=dict)
    hole_state: Any = None
    # 最近一次工具调用的结构化事实（delta / 写入文件 / 内容哈希）。
    # 埋点读它，而不是从 args 里猜 —— 空写入与「文件未变化」正是这么区分的。
    last_meta: dict[str, Any] = field(default_factory=dict)
    # 项目根：.harness 下的记忆视图（事件 / 轮次 / 分块）都在这里。
    root: Path | None = None

    def __post_init__(self) -> None:
        self.workspace = Path(self.workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        if self.audit_path is None:
            self.audit_path = self.workspace.parent / "audit.jsonl"
        if not self.ignore_patterns:
            self.ignore_patterns = ignore.load(self.workspace)
        if self.mcp_manager is None and self.mcp_cfg:
            self.mcp_manager = mcp.MCPManager(self.mcp_cfg, self.workspace)


def _audit(ctx: ToolContext, name: str, args: dict, result: str, elapsed_ms: int,
           dup: bool = False) -> None:
    """写审计日志（JSONL）。Key 类内容在此脱敏。"""
    if not ctx.audit_path:
        return
    safe_args = {k: (ctx.api_key and str(v).replace(ctx.api_key, "***") or str(v))[:200]
                 for k, v in args.items()}
    meta = dict(getattr(ctx, "last_meta", {}) or {})
    if dup:
        # 快捷读没有执行工具，last_meta 还是上一条的；dup 行必须按本次调用重建。
        meta = {"tool": name, "kind": classify(name),
                "file": str(args.get("path") or "")}
    rel = str(meta.get("file") or args.get("path") or "")
    digest = ""
    if rel:
        target = Path(rel)
        if not target.is_absolute():
            target = Path(ctx.workspace) / rel
        try:
            digest = hashlib.sha256(target.read_bytes()).hexdigest()[:16]
        except OSError:
            digest = ""
    add = int(meta.get("delta_add", 0) or 0)
    delete = int(meta.get("delta_del", 0) or 0)
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "tool": name, "role": ctx.role,
             "args": safe_args, "result_chars": len(result), "elapsed_ms": elapsed_ms,
             # CHG-27：audit 六字段，与快照/日志同源
             "kind": meta.get("kind", ""), "file": rel, "content_hash": digest,
             "hole": meta.get("hole", ""), "delta": f"{add}/{delete}",
             "dup": bool(meta.get("dup", False) or dup)}
    with open(ctx.audit_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _shrink_test_output(text: str, keep_lines: int = 30) -> str:
    """测试日志压缩：只保留失败相关行与最后的统计行（v2.1 §15 ④）。"""
    lines = text.splitlines()
    pattern = re.compile(r"FAILED|ERROR|Error|assert|Traceback|passed|failed|error")
    kept = [ln for ln in lines if pattern.search(ln)]
    if not kept:
        kept = lines[-keep_lines:]
    tail = [ln for ln in lines if re.search(r"\d+ (passed|failed)", ln)]
    result = kept[:keep_lines] + (tail[-1:] if tail else [])
    return "\n".join(result)


def _externalize(ctx: ToolContext, text: str) -> str:
    """超阈值外置：历史里只留摘要 + 路径，不放全文。

    统一在 execute_tool 里调用一次，而不是每个工具各写一遍 ——
    分散写一定会有漏网的工具，漏掉的那个就是上下文爆炸的那个。
    """
    if len(text) <= ctx.externalize_threshold:
        return text
    if ctx.cache is None:
        # 没有缓存目录时也不能把长文本塞进历史 —— 截断并说明，比撑爆上下文好
        return text[:ctx.externalize_threshold] + "\n…（已截断，未配置缓存目录无法外置）"
    try:
        # 摘要只取 120 字：加上路径与说明，整条回给模型的文本控制在 300 字内。
        # 外置的意义就是让历史里只留"线索"，留太多等于没外置。
        ext: Externalized = ctx.cache.externalize(
            text, ctx.externalize_threshold, summary_chars=120)
    except OSError as exc:
        # 落盘失败（磁盘满/权限）不能让工具调用整个失败，降级为截断
        return text[:ctx.externalize_threshold] + f"\n…（外置失败 {exc}，已截断）"
    ctx.task_ext_files.add(Path(ext.path))
    # 只登记"路径 + 内容哈希"，不存正文：副本清理后，续跑仍能按哈希比对。
    ctx.cache.index_add(ctx.task_id, Path(ext.path).name, text)
    return (f"结果已外置（{ext.original_chars} 字）→ {ext.path}\n"
            f"{ext.summary}")


def _require_hole(ctx: ToolContext, hole_id: str, what: str) -> None:
    """查固定小洞表；关闭或组合未登记时拒绝，并把原因原样回给模型。

    裁决权在代码侧：模型的 intent 只能说明意图，不能把关闭的洞打开
    （CHG-29/30 的分工）。拒绝文案要给出可操作的改法，否则模型只会
    盲目重试同一次调用。
    """
    reason = holes.require(getattr(ctx, "hole_state", None), hole_id,
                           getattr(ctx, "holes_cfg", None))
    if reason:
        raise ToolError(f"{what}被固定小洞拦住：{reason}")
    if getattr(ctx, "last_meta", None) is not None:
        ctx.last_meta["hole"] = hole_id


def _check_write_permission(ctx: ToolContext, rel_path: str) -> None:
    """写权限硬拦截 + 敏感文件拦截 + 单一写者令牌校验。

    返回归一化后的路径 —— **调用方必须用它去写盘**。
    以前这里只做检查、不返回值，调用方拿原始字符串 resolve_path，
    于是"检查用原始串、写入用解析结果"两者不一致：
    Coder 写 `src/../tests/evil.py` 能通过 `src/` 前缀检查，
    实际却落到 tests/ —— 角色隔离被绕过（实测确认）。
    """
    normed = normalize_rel(rel_path)
    if sandbox.is_sensitive(normed):
        raise ToolError(f"拒绝写入敏感文件: {normed}")
    if ignore.is_ignored(normed, ctx.ignore_patterns):
        raise ToolError(f"拒绝写入 .agentignore 排除的文件: {normed}")
    if ctx.single_writer and ctx.writer and ctx.writer != ctx.role:
        # 写者令牌已被别的角色持有 —— 说明出现了并发写。
        # 宁可拒绝也不能放行：写冲突造成的文件损坏极难排查。
        raise ToolError(
            f"写者令牌当前由 {ctx.writer} 持有，{ctx.role} 不能同时写入。"
            f"P1 阶段是串行执行，出现这条说明编排顺序出了问题")
    first = normed.split("/", 1)[0]
    if first in (".harness", ".agent_cache", ".agent_logs", ".git",
                 ".worktrees", ".pytest_cache", ".ruff_cache"):
        raise ToolError(
            f"{first}/ 是工具内部状态，模型不能直接写；请用任务/工具接口更新")
    allowed = ctx.allowed_write_paths or WRITE_PERMISSION.get(ctx.role, [])
    if ctx.role == "Coder" and (normed == "tests" or normed.startswith("tests/")):
        raise ToolError(f"角色 {ctx.role} 不能写 {normed}；测试由 Tester 负责")
    if not _path_allowed(normed, allowed):
        raise ToolError(
            f"角色 {ctx.role} 无权写入 {normed}；允许的路径前缀: {allowed}"
        )
    # assets/ 是 CHG-26 开的一个固定小洞：能写，但必须显式登记、可单独关。
    if normed == "assets" or normed.startswith("assets/"):
        _require_hole(ctx, holes.ASSETS_WRITE, f"写入 {normed}")
    return normed


def normalize_rel(rel: str) -> str:
    r"""把任意写法的相对路径规范成 posix 相对路径；越界直接拒绝。

    为什么必须做（两个实测出来的坑）：

    1. **Windows 反斜杠**：模型在 Windows 上常写 `src\main.py`，
       而权限表是 `src/` —— startswith 判否，模型被误判"无权写入"。
    2. **`..` 绕过**：`src/../tests/evil.py` 能通过 `src/` 前缀检查，
       但 resolve_path 后实际写到 tests/。这击穿了
       "Coder 不能改测试"这条地基。

    所以先归一（反斜杠转正斜杠、折叠 `.` 与 `..`），再按路径段判断。
    """
    text = (rel or "").replace("\\", "/")
    if not text or os.path.isabs(text) or text.startswith("/"):
        raise ToolError(f"路径必须是相对路径: {rel!r}")
    # 关键：normpath 在 Windows 上会把 `/` 再转回 `\`，
    # 而权限表与后续比较都用 posix 分隔符。少了最后这一步 replace，
    # `normalize_rel("src/a.py")` 会返回 `src\a.py`，
    # `_path_allowed` 判否，于是 Windows 上 Coder / Tester / single
    # 写任何文件都报"无权写入"（实测：18 个测试失败的主因）。
    normed = os.path.normpath(text).replace("\\", "/")
    # normpath 后仍以 .. 开头 = 确实越出工作区
    if normed == ".." or normed.startswith("../"):
        raise ToolError(f"路径越界（不允许 ..）: {rel}")
    if normed in (".", ""):
        raise ToolError(f"路径无效: {rel!r}")
    return normed


def _path_allowed(normed: str, allowed: list[str]) -> bool:
    """按路径段判断，而不是裸 startswith。

    裸 startswith 的两个问题（都实测过）：
      * `srcs/evil.py`.startswith("src") 为 True —— 长得像就放行了；
      * 归一化前的 `src/../tests/x.py` 也过。
    归一之后再用 `p/` 前缀比较，两者都堵住。
    """
    for prefix in allowed:
        seg = prefix.replace("\\", "/").strip("/")
        if seg == "*":
            return True
        if not seg:
            continue
        if normed == seg or normed.startswith(seg + "/"):
            return True
    return False


# 只按扩展名拦截真正会读成乱码的二进制格式；.obj / .gltf / .svg 是文本，不在此列。
BINARY_ASSET_SUFFIXES = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico", ".tif", ".tiff",
    ".glb", ".stl", ".fbx", ".blend", ".3ds",
    ".wav", ".mp3", ".ogg", ".flac", ".m4a",
    ".zip", ".7z", ".tar", ".gz", ".pkl", ".npy", ".npz", ".ttf", ".otf",
})


def _is_binary_asset(rel: str) -> bool:
    """是否是应当"只给路径、不读内容"的二进制素材。"""
    return Path(rel.replace("\\", "/")).suffix.lower() in BINARY_ASSET_SUFFIXES


def tool_read_file(ctx: ToolContext, args: dict) -> str:
    """读取文件；越界、敏感文件与二进制素材一律拒绝。

    这里显式外置一次，而不是依赖 execute_tool 的统一入口：
    读文件是最容易返回长文本的操作（一个大文件就几万字），
    显式写在这里，即使将来有人绕过统一入口直接调本函数，也带不出长文本。
    """
    rel = args["path"]
    if sandbox.is_sensitive(rel):
        raise ToolError(f"拒绝读取敏感文件: {rel}")
    # 外置缓存是系统自己生成的取回通道，不受 .agent_cache/ 黑名单影响。
    if (not _is_external_ref(rel)
            and ignore.is_ignored(rel, ctx.ignore_patterns)):
        raise ToolError(f"拒绝读取 .agentignore 排除的文件: {rel}")
    if _is_binary_asset(rel):
        raise ToolError(
            f"{rel} 是二进制素材，读出来只会是乱码。"
            "请在代码里按路径引用它（例如 assets/xxx.png），不要 read_file。")

    # 外置文件存在项目根的 .agent_cache/，不在工作区内 ——
    # 直接 resolve_path 必然报"文件不存在"。而模型刚拿到外置提示
    # （"见 .agent_cache/ext-xxx.txt"）后一定会去读它，于是白费一步还报错。
    # 这里给"系统自己外置出去的文件"开一条取回通道：按文件名限定，
    # 不是把整个 .agent_cache 放开，更不是把工作区边界放宽。
    # 工作区里真有同名文件时按普通文件读，避免 ext-*.txt 被误判为缓存引用。
    # 绝对路径不参与这个判断：外置提示给的就是绝对路径，模型可能整条照抄。
    workspace_file = None
    if not Path(rel).is_absolute():
        try:
            workspace_file = sandbox.resolve_path(ctx.workspace, rel)
        except sandbox.SandboxError:
            workspace_file = None
    is_workspace_file = workspace_file is not None and workspace_file.is_file()
    if (_is_external_ref(rel) and ctx.cache is not None
            and not is_workspace_file):
        # 取回通道是一个固定小洞：只认 ext-*.txt + 受控缓存目录两个条件，
        # 不是"把 .agent_cache 整个放开"（CHG-27 的 EXT_RETRIEVE）。
        _require_hole(ctx, holes.EXT_RETRIEVE, f"取回外置文件 {rel}")
        target = ctx.cache.dir / PurePosixPath(rel.replace("\\", "/")).name
        if not target.is_file():
            raise ToolError(f"外置文件已失效（可能被清理）: {rel}")
        # 关键：这里**不能再外置**。
        # 原实现对取回结果又调了一次 _externalize，于是：
        #   read(big.txt) → 外置成 ext-A → read(ext-A) → 外置成 ext-B → …
        # 模型永远拿不到全文，只会不断追着新路径烧步数和预算（实测确认）。
        # 取回通道的意义就是"把全文拿回来"，所以直接返回，最多截断。
        full = target.read_text(encoding="utf-8", errors="replace")
        total = len(full)
        limit = ctx.externalize_threshold * 6
        if len(full) > limit:
            full = (full[:limit]
                    + f"\n…（外置文件共 {total} 字符，已截断到 {limit}。"
                      f"如需其余部分请缩小读取范围）")
        return AlreadySized(f"【版本 {_content_version(full)}】\n{full}")

    target = sandbox.resolve_path(ctx.workspace, rel)
    if not target.is_file():
        raise ToolError(f"文件不存在: {rel}")

    # 结果缓存：模型常在同一步里连读同一个文件、或反复重读未变化的文件。
    # ResultCache 的 get/put/cache_key 一直写着但**没人调用**；
    # 接上后未变化的文件返回一行短标记，而不是把全文再塞回上下文。
    #
    # 注意作用域：磁盘缓存是跨任务共享的。只有**本轮已经完整返回过**的内容
    # 才能压成标记；否则 Coder 读过的文件会让 Tester 只拿到一句"未变化"，
    # 而 Tester 的全新上下文里根本没有内容（实测确认）。
    fp = cache.file_fingerprint(target)
    ranged = "start" in args or "end" in args
    key = None if ranged else _cache_key(ctx, "read_file", {"path": rel}, [target])
    hit = None if ranged else _cache_get(ctx, "read_file", {"path": rel}, [target], key=key)
    if hit is not None and hit.startswith(fp + "|"):
        content = hit[len(fp) + 1:]
        if key is not None and key in ctx.seen_reads:
            return AlreadySized(
                f"【版本 {_content_version(content)}】\n"
                f"文件未变化（本轮已读过，{len(content)} 字符；内容就在上文）。")
        # 缓存来自别的角色/别的运行：本轮没读过，必须把内容交出来
        if key is not None:
            ctx.seen_reads.add(key)
        delivered = _deliver_read(ctx, rel, content, args)
        return AlreadySized(f"【版本 {_content_version(content)}】\n{delivered}")
    content = target.read_text(encoding="utf-8", errors="replace")
    if key is not None:
        _cache_put(ctx, "read_file", {"path": rel}, [target],
                   fp + "|" + content, key=key)
        ctx.seen_reads.add(key)
    try:
        digest = hashlib.sha256(target.read_bytes()).hexdigest()[:16]
    except OSError:
        digest = "missing"
    memory.index_file(_project_root(ctx), rel, digest, len(content))
    delivered = _deliver_read(ctx, rel, content, args)
    return AlreadySized(f"【版本 {_content_version(content)}】\n{delivered}")


# 主动读单次直接给的上限（字符）。超过才切块，短文件绝不切 ——
# 日志里最大的文件才 5708 字，为"有索引"把 478 字的 config.py 也切块，
# 反而多一次往返（v1.8 §4）。
READ_INLINE_LIMIT = 12000


def _slice_lines(content: str, args: dict) -> str | None:
    """按 start/end 行范围取；没给范围返回 None。"""
    if "start" not in args and "end" not in args:
        return None
    try:
        start = int(args.get("start", 1) or 1)
        end = int(args.get("end", 0) or 0)
    except (TypeError, ValueError) as exc:
        raise ToolError("start / end 必须是整数行号") from exc
    lines = content.splitlines()
    if start < 1 or start > len(lines):
        raise ToolError(f"start 行号越界（文件共 {len(lines)} 行）")
    end = min(len(lines), end or len(lines))
    if end < start:
        raise ToolError("end 不能小于 start")
    body = "\n".join(lines[start - 1:end])
    return f"（行 {start}-{end} / 共 {len(lines)} 行）\n{body}"


def _deliver_read(ctx: ToolContext, rel: str, content: str, args: dict) -> str:
    """主动读的交付方式：短文件直给 / 长文件切块 / 给了行范围只给那几行。

    关键修正（v1.8 §4）：主动点名要读的源文件**不再外置成 ext-***。
    外置两跳的问题实测过 —— read_file 只回"已外置"路径，再读 ext-*
    才拿到全文，两步都进不了按内容哈希的判重。被动结果（run_tests 长
    输出、read_project 全貌）才走外置 + 取回。
    """
    ranged = _slice_lines(content, args)
    if ranged is not None:
        return AlreadySized(ranged)
    if len(content) <= READ_INLINE_LIMIT:
        return AlreadySized(content)
    root = _project_root(ctx)
    chunks = memory.chunk_file(root, rel, content)
    if not chunks:
        return AlreadySized(
            content[:READ_INLINE_LIMIT]
            + f"\n…（文件共 {len(content)} 字符，切块失败，已截断）")
    first = chunks[0]
    text, _meta = memory.read_chunk(root, first["chunk_id"])
    listing = "、".join(
        f"{item['chunk_id']}（行 {item['start']}-{item['end']}）"
        for item in chunks[:12])
    return AlreadySized(
        f"{rel} 共 {len(content)} 字符，已按行切块（{len(chunks)} 块），"
        f"不再外置成 ext。\n块清单：{listing}\n"
        f"--- {first['chunk_id']} ---\n{text}\n"
        f"（其余用 read_chunks(chunk_id) 按需取，一次一块；"
        f"或 read_file 带 start/end 取指定行）")


# 只认 `ext-<任意>-...` 这类系统自己生成的文件名。
# 安全性不靠这个名字有多难猜，而靠两条：
#   ① 必须以 ext- 开头、以 .txt 结尾（不匹配 secret.txt 之类）；
#   ② 必须真的存在于受控的 cache 目录里（下面 read 前会检查）。
# 所以这里不必要求 hex、也不必要求长度 —— 卡太死反而会让
# 模型回读时被拒，又退回"拿不到全文"的老问题。
def _cache_key(ctx: ToolContext, tool: str, args: dict, deps) -> str | None:
    """缓存键；没接缓存目录时返回 None。"""
    if ctx.cache is None:
        return None
    try:
        return cache.cache_key(tool, args, deps, ctx.workspace)
    except (OSError, ValueError):
        return None


def _cache_get(ctx: ToolContext, tool: str, args: dict, deps,
               key: str | None = None) -> str | None:
    """取缓存结果；没接缓存目录时返回 None（不是错误）。"""
    if ctx.cache is None:
        return None
    try:
        return ctx.cache.get(key or cache.cache_key(tool, args, deps, ctx.workspace))
    except (OSError, ValueError):
        return None      # 缓存不可用不该让工具调用失败


def _cache_put(ctx: ToolContext, tool: str, args: dict, deps, value: str,
               key: str | None = None) -> None:
    if ctx.cache is None:
        return
    try:
        ctx.cache.put(key or cache.cache_key(tool, args, deps, ctx.workspace), value)
    except (OSError, ValueError):
        pass             # 写不进缓存只是没优化，不能算失败


EXTERNAL_NAME_RE = re.compile(r"^ext-[A-Za-z0-9_-]{3,}\.txt$")


def _is_external_ref(rel: str) -> bool:
    r"""是否是系统自己外置出去的文件引用。

    按**文件名格式**匹配而不是要求路径里含 `.agent_cache`：
    外置提示给的是绝对路径，模型回读时可能只截出文件名、
    也可能整条照抄 —— 要求路径片段会让它时灵时不灵。
    文件名本身是系统生成的（`ext-<hex>.txt`），且必须真的存在于
    受控的 cache 目录里才认，这两条足够保证不会误开工作区边界。

    Windows 上模型可能写 `.agent_cache\ext-x.txt`，先转 posix 再取名字。
    """
    name = PurePosixPath(rel.replace("\\", "/")).name
    return bool(EXTERNAL_NAME_RE.match(name))


# 单文件建议上限（字符）。超过就在返回值里提示模型拆分。
# 为什么是"提示"不是"拒绝"：模型已经把内容生成完了，
# 拒绝等于这些 token 全白花，而且它多半会原样重试一遍。
# 而它下次**看见**这个提示后就会自己拆 —— 这是反馈，不是拦截。
DEFAULT_MAX_FILE_CHARS = 6000


def _check_python_syntax(rel: str, content: str) -> None:
    """写 .py 前本地语法自检（CHG-32）；毫秒级，绝不走模型往返。"""
    if not rel.endswith(".py"):
        return
    try:
        ast.parse(content)
    except (SyntaxError, ValueError) as exc:
        line = getattr(exc, "lineno", "?")
        msg = getattr(exc, "msg", str(exc))
        raise ToolError(f"{rel} 语法错误（第 {line} 行: {msg}）；文件未写入，请先修正") from exc


def _content_version(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


def _check_expected_version(target: Path, expected: str) -> None:
    if not expected:
        return
    current = target.read_text(encoding="utf-8") if target.is_file() else ""
    actual = _content_version(current)
    if expected != actual:
        preview = current[:1200]
        raise ToolError(
            f"版本冲突：expected_version={expected}，当前版本={actual}。"
            f"文件已被改动，请基于最新内容重试。\n--- 最新内容（前 {len(preview)} 字） ---\n{preview}")


def _atomic_write(target: Path, content: str) -> None:
    tmp = target.with_name(target.name + f".tmp-atomic-{os.getpid()}")
    try:
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _capture_baseline(ctx: ToolContext, rel: str) -> None:
    """第一次改任务文件前留基线，供 Diff 审阅/拒绝回滚。"""
    try:
        from ..harness import versions
        if ctx.task_id and ctx.root:
            versions.capture_baseline(ctx.root, ctx.task_id, ctx.workspace, rel)
    except Exception:
        pass


def tool_write_file(ctx: ToolContext, args: dict) -> str:
    """写入文件；父目录自动创建。过大则提示拆分。"""
    rel = _check_write_permission(ctx, args["path"])
    _capture_baseline(ctx, rel)
    # 用检查返回的归一化路径写盘 —— 检查与写入必须是同一个路径，
    # 否则 again 出现"检查 src/ 通过、实际写到 tests/"的绕过。
    target = sandbox.resolve_path(ctx.workspace, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    content = args["content"]
    _check_python_syntax(rel, content)
    _check_expected_version(target, str(args.get("expected_version") or ""))
    previous = target.read_text(encoding="utf-8") if target.is_file() else None
    _atomic_write(target, content)
    # 内容相同 = 没有改动：记 +0 -0，避免"空写入/同文重写"被当成换挡依据。
    _note_write(ctx, rel, 0 if previous == content else
                len(content.encode("utf-8")), 0, content)


    limit = _max_file_chars(ctx)
    size = len(content)
    if limit > 0 and size > limit:
        msg = f"已写入 {rel}（{size} 字符）"
        hint = (
            f"[!] 这个文件超过建议上限 {limit} 字符。"
            f"下次请把同类逻辑拆成多个模块（如 {_split_hint(rel)}），"
            f"每个文件保持在 {limit} 字符以内 —— "
            "单文件过大会让后续步骤的上下文迅速耗尽，任务常因此撞预算上限。")
        return msg + "\n" + hint
    return f"已写入 {rel}（{size} 字符）\n【版本 {_content_version(content)}】"


def apply_patch(text: str, old: str, new: str) -> str:
    """局部替换。old 必须在 text 中唯一 —— 这是可靠性的全部来源。

    为什么必须有唯一性检查：aider / Claude Code 都是这么做的。
    不唯一就拒绝并要求模型补上下文，而不是"替换第一个"或"全部替换"——
    那两种行为都不可预测，模型也无法从结果里学到正确用法。
    """
    if not old:
        raise ToolError("old_string 不能为空")
    count = text.count(old)
    if count == 0:
        raise ToolError("old_string 未找到，请先 read_file 确认原文")
    if count > 1:
        raise ToolError(f"old_string 在文件中出现 {count} 次，"
                        f"请带上更多上下文使其唯一")
    return text.replace(old, new, 1)


def tool_apply_patch(ctx: ToolContext, args: dict) -> str:
    """局部修改文件。这是**输出侧**最大的一刀。

    整文件 write_file 改 3 行也要重发 200 行（约 2000 token）；
    而输出单价是输入的 2 倍，所以省输出比省输入更值钱。
    示例实测同一处修改：165 token → 33 token。
    """
    rel = _check_write_permission(ctx, args["path"])
    _capture_baseline(ctx, rel)
    target = sandbox.resolve_path(ctx.workspace, rel)
    if not target.is_file():
        raise ToolError(f"文件不存在，无法打补丁: {rel}")
    old = args.get("old_string", "")
    new = args.get("new_string", "")
    # Windows 编辑器常写 UTF-8 BOM；不去掉会让首行 old_string 对不上，
    # 随后语法检查把 BOM 当非法字符，模型只能整文件重写。
    original = target.read_text(encoding="utf-8-sig")
    _check_expected_version(target, str(args.get("expected_version") or ""))
    try:
        patched = apply_patch(original, old, new)
    except ToolError:
        raise
    except Exception as exc:      # 兜底但完整回传，不吞掉 traceback
        raise ToolError(f"打补丁失败: {type(exc).__name__}: {exc}") from exc
    _check_python_syntax(rel, patched)
    _atomic_write(target, patched)
    delta = len(patched) - len(original)
    # 病历单（CHG-13）与埋点（CHG-14）都读这里：+N -M 是"改没改"的唯一判据。
    _note_write(ctx, rel, 0 if patched == original else len(new.encode("utf-8")),
                0 if patched == original else len(old.encode("utf-8")), patched)
    return (f"已修改 {rel}（{len(original)} → {len(patched)} 字符，{delta:+d}）\n"
            f"【版本 {_content_version(patched)}】")


def _note_write(ctx: ToolContext, rel: str, add: int, delete: int, text: str) -> None:
    """记录一次写入的客观事实：文件、+N -M、内容哈希。

    哈希给变更流与续跑快照共用（同一份事实两个出口），
    不再各算一遍 —— 各算一遍就有对不上的可能。
    """
    meta = getattr(ctx, "last_meta", None)
    if meta is None:
        return
    meta.update({
        "file": rel,
        "delta_add": int(add),
        "delta_del": int(delete),
        "hash": hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12],
    })

def tool_delete_file(ctx: ToolContext, args: dict) -> str:
    """删除工作区内的单个文件。

    v1.3 的真实日志里，模型为了“删临时文件”写了空内容假装删除，
    导出时仍把文件带到桌面。给一个真正的删除动作，比让模型继续造假干净。
    只删文件、不删目录；仍然走写权限与敏感文件检查。
    """
    rel = _check_write_permission(ctx, args["path"])
    target = sandbox.resolve_path(ctx.workspace, rel)
    if target.is_dir():
        raise ToolError(f"delete_file 只能删文件，不删目录: {rel}")
    if not target.is_file():
        raise ToolError(f"文件不存在，无法删除: {rel}")
    size = target.stat().st_size
    target.unlink()
    _note_write(ctx, rel, 0, size, "")
    return f"已删除 {rel}"


def _max_file_chars(ctx: ToolContext) -> int:
    """单文件上限，来自配置；0 表示不限制。"""
    cfg = ctx.sandbox_cfg or {}
    return int(cfg.get("max_file_chars", DEFAULT_MAX_FILE_CHARS))


def _split_hint(rel: str) -> str:
    """给一个具体的拆分建议文件名 —— 说"拆成多个模块"太空泛，
    模型不知道该叫什么。给个例子它就知道该怎么组织。"""
    # 统一用 posix：原实现在 Windows 上会产出 `src\snake/pages_part1.py`
    # 这种混合分隔符（Path.parent 保留反斜杠，而拼的是正斜杠）——
    # 实测就是这条让 tests/test_file_split.py 在 Windows 上失败。
    posix = PurePosixPath(rel.replace("\\", "/"))
    stem = posix.stem
    suffix = posix.suffix or ".py"
    parent = posix.parent
    base = f"{parent}/" if str(parent) not in ("", ".") else ""
    return f"{base}{stem}_part1{suffix}、{base}{stem}_part2{suffix}"


def _project_root(ctx: ToolContext) -> Path:
    """定位项目根（.harness 所在层）：事件、轮次视图、分块都在它下面。"""
    if getattr(ctx, "root", None) is not None:
        return Path(ctx.root)
    workspace = Path(ctx.workspace)
    for candidate in (workspace, workspace.parent):
        if (candidate / ".harness").is_dir():
            return candidate
    return workspace


def tool_read_round(ctx: ToolContext, args: dict) -> str:
    """按轮次回读记忆（v1.8 §7）：只取那一轮，不取整段 history。

    回读本身是一次 READ：会被段序列计数、也吃 dup 判定 ——
    否则"按需回读"能变相绕过 12 组护栏与 loop_detected。
    """
    try:
        round_no = int(args.get("round", 0) or 0)
    except (TypeError, ValueError) as exc:
        raise ToolError("round 必须是整数轮次号") from exc
    task_id = str(args.get("task_id") or ctx.task_id or "")
    if not task_id:
        raise ToolError("没有任务 ID，无法回读轮次")
    if round_no <= 0:
        raise ToolError("round 从 1 开始；可用 views/rounds.jsonl 里的轮次号")
    text = memory.render_round(_project_root(ctx), task_id, round_no)
    if not text:
        raise ToolError(f"没有 {task_id} 第 {round_no} 轮的记录（轮次号或任务不对）")
    return AlreadySized(text)


def tool_read_chunks(ctx: ToolContext, args: dict) -> str:
    """按 chunk_id 取回长文件的某一块；一次只给一块，避免把全文灌回来。"""
    chunk_id = str(args.get("chunk_id", "") or "").strip()
    if not chunk_id:
        raise ToolError("chunk_id 不能为空")
    text, meta = memory.read_chunk(_project_root(ctx), chunk_id)
    if not text:
        raise ToolError(f"chunk 不存在或已清理: {chunk_id}")
    head = (f"【{meta.get('file', '')} 行 {meta.get('start')}-{meta.get('end')}"
            f" · {meta.get('chars', len(text))} 字符】\n")
    return AlreadySized(head + text)


def tool_search_project(ctx: ToolContext, args: dict) -> str:
    """按关键词/符号在项目里定位，给大项目一个轻量检索入口。"""
    query = str(args.get("query", "") or "").strip()
    path = str(args.get("path", "") or "").strip()
    glob = str(args.get("glob", "") or "").strip()
    limit = max(1, min(80, int(args.get("max_results", 20) or 20)))
    rows = code_search.search(ctx.workspace, query, path=path, glob=glob,
                              max_results=limit)
    symbols = []
    if len(query) <= 40 and " " not in query:
        symbols = code_search.find_symbols(ctx.workspace, query, max_results=limit)
    seen = {(r["path"], r["line"]) for r in rows}
    rows += [r for r in symbols if (r["path"], r["line"]) not in seen]
    if not rows:
        return f"没有找到包含 {query!r} 的代码（已跳过依赖/构建目录）。"
    out = [f"找到 {len(rows)} 处（最多 {limit}）："]
    for item in rows[:limit]:
        out.append(f"{item['path']}:{item['line']}: {item['text']}")
    return "\n".join(out)


def tool_read_project(ctx: ToolContext, args: dict) -> str:
    """读取项目概览：目录 + 文件大小 + 关键文件开头 + Python 符号。

    返回 AlreadySized：概览本身就是"预处理过的短文本"，
    再走一次外置只会把它变成路径 + 120 字摘要，等于没读。
    默认 5000 字符（约 1.7K token），比逐个 read_file 省一个数量级。
    """
    rel = str(args.get("path", ".") or ".")
    root = sandbox.resolve_path(ctx.workspace, rel)
    if not root.is_dir():
        raise ToolError(f"不是目录: {rel}")

    try:
        limit = int(args.get("max_chars", project_reader.DEFAULT_MAX_CHARS))
    except (TypeError, ValueError):
        limit = project_reader.DEFAULT_MAX_CHARS
    limit = max(1000, min(8000, limit))

    try:
        summary = project_reader.summarize_project(root, max_chars=limit)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    if summary.files == 0:
        return AlreadySized("（目录为空，或只有被跳过的缓存/隐藏文件）")
    return AlreadySized(summary.text)


def tool_list_files(ctx: ToolContext, args: dict) -> str:
    """列出工作区文件树（跳过 .git / 缓存 / node_modules），目录一并列出。

    为什么目录也要列：工作区初始只有空的 src/ 与 tests/，
    只列文件会得到"（空目录）"，模型据此判断"无事可做"而直接收尾 ——
    实际发生过。列出目录它才知道该往哪写。
    """
    skip = {".git", ".agent_cache", "__pycache__", "node_modules", ".worktrees"}
    files: list[str] = []
    dirs: list[str] = []
    root = ctx.workspace
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        dirnames[:] = [d for d in dirnames if d not in skip
                       and not ignore.is_ignored(
                           (rel_dir / d).as_posix(), ctx.ignore_patterns)]
        for name in dirnames:
            rel = (rel_dir / name).as_posix()
            dirs.append(rel + "/")
        for name in filenames:
            rel = (rel_dir / name).as_posix()
            if not ignore.is_ignored(rel, ctx.ignore_patterns):
                files.append(rel)

    lines: list[str] = []
    if dirs:
        lines.append("[目录] " + " ".join(sorted(dirs)[:60]))
    if files:
        lines.append("[文件] " + " ".join(sorted(files)[:200]))
    if not lines:
        return "（工作区完全为空）"
    return "\n".join(lines)


def tool_run_tests(ctx: ToolContext, args: dict) -> str:
    """沙箱内跑 pytest，返回压缩后的失败信息。"""
    cfg = ctx.sandbox_cfg or {}
    raw = str(args.get("target", "tests/") or "tests/")
    if "ruff" in raw or "py_compile" in raw:
        raise ToolError(
            "run_tests 只接受 pytest 目标（如 tests/）；"
            "ruff / py_compile 由验收命令自动执行，不要通过 run_tests 调用。")
    target = _clean_test_target(raw)
    timeout = int(cfg.get("timeout_seconds", 30))
    result = sandbox.run_command(
        ["python", "-m", "pytest", *target, "-q", "--tb=short"],
        cwd=ctx.workspace,
        cpu_seconds=int(cfg.get("cpu_seconds", 30)),
        memory_mb=int(cfg.get("memory_mb", 512)),
        max_processes=int(cfg.get("max_processes", 64)),
        timeout=timeout,
    )
    if result.timeout:
        return f"测试超时被终止（{timeout}s）。请缩小测试范围或修复死循环。"
    # 用 join 而非 a + ("\n" + b if b else "")：后者在只有 stderr 时会多出前导换行，
    # 且依赖条件表达式的优先级，一眼看不出对错。
    combined = "\n".join(part for part in (result.stdout, result.stderr) if part)
    # 同 read_file：测试输出动辄几千行，显式外置一次，不依赖统一入口
    return _externalize(ctx, _shrink_test_output(combined))


def _clean_test_target(raw: str) -> list[str]:
    """把模型给的 target 拆成安全的目标列表。

    为什么要处理：模型会传 "tests/test_x.py -q" 这种带参数的写法，
    直接当一个路径传进 pytest 就变成
    `pytest "tests/test_x.py -q"`，于是报
    "file or directory not found: tests/test_x.py -q" ——
    文件明明存在，报错却说找不到，非常误导（真实发生过）。

    做法：按空白拆开，**丢弃所有 - 开头的项**。因为 -q / --tb 这些
    本命令已经固定带上了，让模型传进来只会重复或冲突；
    顺带也堵掉了通过 target 注入任意 pytest 参数的口子。
    """
    parts = str(raw or "tests/").split()
    kept = [p for p in parts if p and not p.startswith("-")]
    return kept or ["tests/"]


_WEB_CLIENTS: dict[str, web.WebClient] = {}


def _web_client(ctx: ToolContext) -> web.WebClient:
    """取联网客户端；同一配置复用同一个实例。

    为什么必须复用：WebClient 内部持有 RateLimiter，
    每次调用都 new 一个的话 `_last` 每次归零 ——
    README 宣称的 100/25/2 QPS **实际一条都不生效**（审查实测确认）。
    按配置指纹缓存实例，限速状态才能跨调用保留。

    未启用或未接护栏时直接拒绝，不做静默降级。
    """
    cfg = ctx.web_cfg or {}
    if not cfg.get("enabled", False):
        raise ToolError("联网检索未启用（config.web.enabled=false）。如需启用请显式打开。")
    if ctx.guard is None:
        raise ToolError("未接入预算护栏，拒绝发起按次计费请求（联网检索按次计费，不走 token 护栏）")

    # 配置指纹：限速参数变了才换实例，否则复用（保住 RateLimiter 状态）
    import hashlib as _hashlib
    import json as _json
    _sig = _hashlib.md5(_json.dumps({
        "base_url": str(ctx.web_cfg.get("base_url", "")),
        "timeout": int(cfg.get("timeout_seconds", 60)),
        "max_retries": int(cfg.get("max_retries", 3)),
        "search_qps": float(cfg.get("search_qps", 100)),
        "fetch_qps": float(cfg.get("fetch_qps", 25)),
        "per_domain_qps": float(cfg.get("per_domain_qps", 2)),
    }, sort_keys=True).encode()).hexdigest()[:16]
    cached = _WEB_CLIENTS.get(_sig)
    if cached is not None:
        cached.api_key = ctx.api_key      # Key 可能更新，限速状态保留
        return cached
    client = web.WebClient(
        api_key=ctx.api_key,
        base_url=str(ctx.web_cfg.get("base_url", "https://api.deepseek.com")),
        timeout=int(cfg.get("timeout_seconds", 60)),
        max_retries=int(cfg.get("max_retries", 3)),
        search_qps=float(cfg.get("search_qps", 100)),
        fetch_qps=float(cfg.get("fetch_qps", 25)),
        per_domain_qps=float(cfg.get("per_domain_qps", 2)),
    )
    _WEB_CLIENTS[_sig] = client
    return client


def tool_web_search(ctx: ToolContext, args: dict) -> str:
    """联网搜索。count 不影响单价，单次取满更划算；空结果不计费。"""
    _require_hole(ctx, holes.NET_ENDPOINT, "联网搜索")
    client = _web_client(ctx)
    result = client.search(
        query=str(args.get("query", "")),
        count=int(args.get("count", ctx.web_cfg.get("count", 10))),
        need_content=bool(args.get("need_content", ctx.web_cfg.get("need_content", False))),
    )
    if not result.ok:
        raise ToolError(f"搜索失败: {result.error}")
    if result.billed:
        ctx.guard.consume_call()  # 只有产生结果才记一次费
    return result.text


def tool_web_fetch(ctx: ToolContext, args: dict) -> str:
    """抓取网页。正文经注入防护包裹后外置。"""
    _require_hole(ctx, holes.NET_ENDPOINT, "抓取网页")
    client = _web_client(ctx)
    result = client.fetch(url=str(args.get("url", "")))
    if not result.ok:
        raise ToolError(f"抓取失败: {result.error}")
    if result.billed:
        ctx.guard.consume_call()
    return result.text


def tool_mcp_call(ctx: ToolContext, args: dict) -> str:
    """调用配置好的 MCP server；默认关闭，启用后也只走白名单命令。"""
    if ctx.mcp_manager is None:
        raise ToolError("MCP 未启用（config.mcp.enabled=false）")
    _require_hole(ctx, holes.LOCAL_BINARY, "调用本机 MCP server")
    server = str(args.get("server", "")).strip()
    tool = str(args.get("tool", "")).strip()
    arguments = args.get("arguments") or {}
    if not server or not tool:
        raise ToolError("mcp_call 需要 server 与 tool")
    if not isinstance(arguments, dict):
        raise ToolError("mcp_call.arguments 必须是对象")
    try:
        return ctx.mcp_manager.call(server, tool, arguments)
    except mcp.MCPError as exc:
        raise ToolError(str(exc)) from exc


def tool_finish(ctx: ToolContext, args: dict) -> str:
    """声明完成。"""
    return f"FINISH: {args.get('summary', '')}"


# Planner 可指派的角色；不含 Planner 自身 —— 子任务不该再拆一层 Planner。
ASSIGNABLE_ROLES = ("Coder", "Tester", "Reviewer")
MAX_SUBTASKS = 8


def validate_subtask_specs(raw: list, known_ids: set[str]) -> list[dict[str, Any]]:
    """逐个校验 Planner 给出的子任务，全部通过才返回。

    独立成函数而不是内联在工具里：校验是纯逻辑（不碰任务库、不写盘），
    单独放出来既好测，也让工具的主体只剩"校验 → 落盘 → 回报"三步。

    全量校验、一次返回，中途不落盘 —— 否则第 3 个出错会留下前 2 个
    半截子任务，那比一个都没有更难收拾。
    """
    specs: list[dict[str, Any]] = []
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ToolError(f"第 {index} 个子任务必须是对象")
        title = str(item.get("title", "")).strip()
        if not title:
            raise ToolError(f"第 {index} 个子任务缺少 title")

        assignee = str(item.get("assignee", "")).strip()
        if assignee not in ASSIGNABLE_ROLES:
            raise ToolError(
                f"第 {index} 个子任务的 assignee 必须是 "
                f"{' / '.join(ASSIGNABLE_ROLES)} 之一，收到 {assignee!r}")

        acceptance = item.get("acceptance")
        if not isinstance(acceptance, dict) or not acceptance.get("commands"):
            raise ToolError(
                f"第 {index} 个子任务缺少可执行的验收命令。格式: "
                '"acceptance": {"commands": ["python -m pytest tests/ -q"], '
                '"assert_points": ["..."]}')

        deps = item.get("depends_on")
        if deps is None:
            deps = []
        elif not isinstance(deps, list):
            raise ToolError(f"第 {index} 个子任务的 depends_on 必须是数组")
        for dep in deps:
            if dep not in known_ids:
                raise ToolError(
                    f"第 {index} 个子任务依赖了不存在的任务 {dep!r}；"
                    f"已知 ID: {sorted(known_ids)}")

        specs.append({"title": title, "assignee": assignee,
                      "acceptance": acceptance, "depends_on": list(deps)})
    return specs


def tool_propose_subtasks(ctx: ToolContext, args: dict) -> str:
    """Planner 把大任务拆成子任务，写入真正的任务库。

    为什么是专用工具，而不是让 Planner 用 write_file 写 tasks.json：
    1. tasks.json 在项目根的 .harness/，压根不在工作区里，write_file 够不着；
    2. 更要命的是，让模型直接改写这个文件等于允许它改验收标准、删任务 ——
       而这正是"任务只能追加、不能删改"这条铁律要防的。
       专用工具只开放"追加子任务"这一个动作，其余一概不接受。
    """
    if ctx.role != "Planner":
        raise ToolError(f"只有 Planner 能拆分子任务，当前角色是 {ctx.role}")
    if ctx.task_store is None:
        raise ToolError("本轮未接入任务库，无法写入子任务")
    if not ctx.task_id:
        raise ToolError("未知父任务 ID，子任务无处挂载")

    raw = args.get("subtasks")
    if not isinstance(raw, list) or not raw:
        raise ToolError("subtasks 必须是非空数组")
    if len(raw) > MAX_SUBTASKS:
        raise ToolError(f"子任务最多 {MAX_SUBTASKS} 个，收到 {len(raw)} 个；请只拆最关键的步骤")

    # 先全量校验再落盘：中途报错会留下半截子任务，那比一个都没有更难收拾
    existing = {t.id for t in ctx.task_store.tasks}
    new_ids = [f"{ctx.task_id}-{i}" for i in range(1, len(raw) + 1)]
    specs = validate_subtask_specs(raw, existing | set(new_ids))

    try:
        created = ctx.task_store.add_subtasks(ctx.task_id, specs)
    except Exception as exc:      # 任务库的拒绝也要回给模型，不能炸掉整轮
        raise ToolError(f"写入子任务失败: {exc}") from exc

    lines = [f"已创建 {len(created)} 个子任务（默认串行：后一个依赖前一个）:"]
    lines += [f"  - {t.id} [{t.assignee}] {t.title}（依赖 {t.depends_on or '无'}）"
              for t in created]
    return "\n".join(lines)


REGISTRY: dict[str, Callable[[ToolContext, dict], str]] = {
    "read_file": tool_read_file,
    "read_project": tool_read_project,
    "search_project": tool_search_project,
    "read_round": tool_read_round,
    "read_chunks": tool_read_chunks,
    "write_file": tool_write_file,
    "apply_patch": tool_apply_patch,
    "delete_file": tool_delete_file,
    "list_files": tool_list_files,
    "run_tests": tool_run_tests,
    "web_search": tool_web_search,
    "web_fetch": tool_web_fetch,
    "mcp_call": tool_mcp_call,
    "finish": tool_finish,
    "propose_subtasks": tool_propose_subtasks,
}


def execute_tool(name: str, args: dict, ctx: ToolContext) -> str:
    """统一入口：分发 + 计时 + 审计 + 埋点。工具错误原样抛出，交给上层回灌给模型。"""
    if name not in REGISTRY:
        raise ToolError(f"未知工具: {name}；可用工具: {sorted(REGISTRY)}")
    started = time.time()
    ctx.last_meta = {"tool": name, "kind": classify(name), "hole": ""}
    try:
        output = REGISTRY[name](ctx, args)
    except (ToolError, sandbox.SandboxError) as exc:
        _finish_meta(ctx, started, failed=True, args=args)
        _audit(ctx, name, args, f"ERROR {exc}", int((time.time() - started) * 1000))
        raise
    except (KeyError, TypeError, ValueError) as exc:
        _finish_meta(ctx, started, failed=True, args=args)
        err = ToolError(f"工具参数错误: {exc}；请按 schema 提供参数")
        _audit(ctx, name, args, f"ERROR {err}", int((time.time() - started) * 1000))
        raise err from exc
    _finish_meta(ctx, started, failed=False, output=output, args=args)
    # 审计记原始输出（排障要看全文），返回给模型的是外置后的短文本 ——
    # 两者不能混为一谈：审计短文本等于丢证据，返回长文本等于撑爆上下文。
    _audit(ctx, name, args, output, int((time.time() - started) * 1000))
    if isinstance(output, AlreadySized):
        return str(output)   # 已处理过长度，不能再外置（否则死循环）
    return _externalize(ctx, output)


def _finish_meta(ctx: ToolContext, started: float, *, failed: bool,
                 output: str = "", args: dict | None = None) -> None:
    """补齐埋点里所有调用都有的事实：耗时、失败、返回长度、有效写入。"""
    meta = getattr(ctx, "last_meta", None)
    if meta is None:
        return
    meta["elapsed_ms"] = int((time.time() - started) * 1000)
    meta["failed"] = bool(failed)
    meta["chars"] = len(output or "")
    meta.setdefault("file", "")
    meta.setdefault("delta_add", 0)
    meta.setdefault("delta_del", 0)
    meta["effective"] = effective_write(meta)
    if not meta.get("file"):
        # v1.9：READ / VERIFY / CLEAN 也要带 file，否则内容哈希判重、
        # B 方案指纹、快照已读清单全都没数据源。
        meta["file"] = str(args.get("path") or args.get("target")
                           or args.get("url") or "")[:200]