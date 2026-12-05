"""Ralph 外循环：一个原子任务 = 一轮，轮末清零上下文，靠文件系统接力。

结构（v2.1 · A6）：
    外循环（本文件）管任务级接力 —— progress.md / lessons.md / tasks.json
    轮内单 Agent 执行 —— 每轮新建 messages，轮末丢弃，防上下文腐烂
"""
from __future__ import annotations

import json
import re

import time
from pathlib import Path
from typing import Any

from ..core import (context as ctxmod, holes, instrument, llm,
                    profile as profilemod, sandbox, throttle)
from ..core.cache import ResultCache
from ..core.control import ControlChannel
from ..core.guard import BudgetExceeded, BudgetGuard
from ..core.costing import CostStats
from ..core.token_meter import TokenMeter
from ..core.logger import RunLogger
from ..core.tools import (WRITE_PERMISSION, ToolContext, ToolError, execute_tool, tools_for_scenario)
from .control import ControlMixin
from .lessons import LessonStore
from .orchestrator import OrchestratorMixin
from .results import RoundResult
from .round_support import RoundSupportMixin
from .tasks import RESUMABLE_REASONS, Task, TaskError, TaskStore
from .verification import VerificationMixin

MAX_TOOL_STEPS = 12
TOOL_CALL_PATTERN = re.compile(r"\{.*?\}", re.DOTALL)
# 稳定规则层与动态任务层的分界。模板必须把"当前任务"放在所有稳定规则之后，
# 这样服务端的前缀缓存才能命中前面那一大段（C-08 / Prefix Caching）。
TASK_CONTEXT_HEADING = "## 当前任务"


def _intent_text(args: dict) -> str:
    """兼容旧调用点：真正的实现已移到 core.instrument（纯函数、可单测）。"""
    return instrument.intent_text(args)


class RalphLoop(ControlMixin, RoundSupportMixin, OrchestratorMixin,
                VerificationMixin):
    """Ralph 外循环的驱动器。

    编排相关的能力（串行执行、Reviewer 分片审查）在 OrchestratorMixin 里 ——
    本文件超过 800 行后拆出去的，职责是"这一轮怎么跟模型对话"，
    而编排关心的是"谁先谁后、能不能放行"。
    """
    def __init__(self, config: dict[str, Any], root: Path, api_key: str,
                 prompt_path: Path | None = None,
                 progress: Any | None = None) -> None:
        sandbox.check_platform()
        self.cfg = config
        self.root = Path(root).resolve()
        self.api_key = api_key
        self.workspace = (self.root / config["workspace"]).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.direct_workspace = bool(config.get("workspace_direct", False))
        self.workspace_base = (self.workspace if self.direct_workspace
                               else self.workspace.parent)
        self._ensure_skeleton()
        self.tasks = TaskStore(self.root / ".harness" / "tasks.json")
        self.lessons = LessonStore(self.root / ".harness" / "lessons.md")
        self.stats = CostStats(
            price_in=float(self.cfg.get("budget", {}).get("price_prompt_per_m", 1.0)),
            price_out=float(self.cfg.get("budget", {}).get("price_completion_per_m", 2.0)),
        )
        self.progress_path = self.root / ".harness" / "progress.md"
        self.cache = ResultCache(self.root / config["cache"]["dir"])

        self.profile = profilemod.load_profile(
            self.root, config.get("profile", profilemod.DEFAULT_PROFILE))
        self.prompt_path = prompt_path or (self.root / "src" / "prompts" / "single_agent.md")
        # 角色提示按文件分开放，避免在一个 md 里按段落切分（切分逻辑本身就是脆弱点）
        self.role_prompt_dir = self.root / "src" / "prompts" / "roles"
        self.guard = BudgetGuard(**config["budget"])
        self.max_tool_steps = int((config.get("budget") or {}).get("max_tool_steps", MAX_TOOL_STEPS) or MAX_TOOL_STEPS)
        self.model_cfg = config["model"]
        self.history: list[dict[str, str]] = []
        self.last_unparsed: str = ""   # 最近一次无法解析的模型输出，用于诊断
        self.last_export = None        # 最近一次成果导出结果
        self.pending_resume_note = ""  # 续跑时注入 system prompt 的进度说明
        self.pending_resume_snapshot = ""  # 续跑快照（只追加到末尾 user）
        self.pending_bug_report = ""   # 结构化病历单（CHG-13，同样只追加末尾 user）
        # 运行中控制：另一个终端写 .harness/control.json，本循环每步读一次。
        self.control = ControlChannel(self.root)
        self._control_poll_seconds = 0.5
        self.last_ctx = None          # 最近一轮的 ToolContext（诊断与测试用）
        self.progress = progress      # 过程展示器；None 表示不输出（测试用）
        self.writer = ""              # 当前持有写权限的角色（单一写者令牌）
        self.last_review = None
        self._budget_task_id = ""          # 当前预算归属的任务
        log_cfg = config.get("logging", {})
        self.logger = RunLogger(self.root / log_cfg.get("dir", "./.agent_logs"),
                                level=log_cfg.get("level", "INFO"),
                                enabled=log_cfg.get("enabled", True))
    def workspace_for(self, task: Task) -> Path:
        """任务的工作区路径。

        两件事都要对，缺一不可：
        1. 不同任务要隔离 —— 共享目录会让上一个任务的文件混进这一个，
           模型去改它、导出时也一起拷走。
        2. 子任务要继承祖先的工作区 —— Coder 在 T-1-1 写的代码，
           Tester 在 T-1-2 必须能看到。各用各目录的话协作根本不成立。

        ID 里的非法字符替换成下划线：任务标题可能带空格、斜杠，
        直接拼路径会出错，甚至拼出指向别处的路径。
        """
        if self.direct_workspace:
            return self.workspace_base
        root_id = task.id
        seen = {root_id}
        while True:
            try:
                current = self.tasks.get(root_id)
            except Exception:
                break
            parent = current.parent
            if not parent or parent in seen:
                break
            seen.add(parent)
            root_id = parent
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", root_id) or "task"
        return (self.workspace_base / safe).resolve()
    def _ensure_skeleton(self, workspace: Path | None = None,
                         profile: profilemod.TaskProfile | None = None) -> None:
        """保证工作区有最小骨架：src/ 与 tests/ 两个目录。

        为什么必须做：验收命令常写成 `python -m pytest tests/ -q`，
        而工作区初始是空的 —— 在空目录里跑这条会得到 rc=4（找不到 tests/）。
        rc=4 是**环境错误**，模型却会当成"自己写错了"去修，越修越偏。

        建好骨架后，同样的命令返回 rc=5（收集不到测试），这才是正确的信号：
        "你还没写测试"，而不是"环境坏了"。

        同时 list_files 不再返回空，模型一进来就知道该往哪写。

        profile 非空时，额外建出该场景的可写目录（写作/调研的 docs/）——
        否则模型第一件事是 write_file docs/report.md，却发现目录要自己猜。
        """
        if self.direct_workspace:
            return
        target = workspace or self.workspace
        for sub in ("src", "tests"):
            (target / sub).mkdir(parents=True, exist_ok=True)
        if profile is not None:
            if profile.name == "code":
                (target / "assets").mkdir(parents=True, exist_ok=True)
            for prefixes in profile.write_permissions.values():
                for prefix in prefixes:
                    clean = prefix.replace("\\", "/").strip("/")
                    if prefix.endswith("/") and clean and not clean.startswith("."):
                        (target / clean).mkdir(parents=True, exist_ok=True)

    # ---------- 上下文构建 ----------

    def _system_prompt(self, task: Task, role: str = "") -> str:
        """每轮重新拼装完整 system prompt（防角色串戏）。

        role 单独传入：Planner 轮要以 Planner 身份说话，身份决定工具与可写路径。

        **顺序即成本**：模板必须把角色定义 / 工作方式 / 输出格式等稳定内容放在
        前面，把任务标题 / 验收标准 / 经验 / 续跑说明放在 TASK_CONTEXT_HEADING
        之后。服务端按前缀逐字节缓存，动态字段越靠前，能命中的稳定前缀越短。
        """
        # 模板来自 .harness/prompts/<场景>.md，不在 Python 里硬编码。
        # 这样换场景（调研 / 写作）只需换一个文件，不用改代码 ——
        # 写在 Python 字符串里的话，"可写路径 src/ 与 tests/"这类句子
        # 会让写报告的模型非常困惑。
        base = profilemod.load_prompt_template(self.root, self.profile)
        # 紧凑而非 indent=2：验收标准每次都要重发给模型，
        # 缩进带来的空格/换行全是白付的 token（几十到上百）。
        acceptance = json.dumps(task.acceptance, ensure_ascii=False,
                                separators=(",", ":"))
        role = role or task.assignee or self.cfg.get("role", "single")
        role_note = ""
        role_file = self.role_prompt_dir / f"{role.lower()}.md"
        if role_file.is_file():
            role_note = role_file.read_text(encoding="utf-8").strip()
        # 可写路径来自场景配置（profile），不再是代码里的常量：
        # 写死成 "src/ 与 tests/" 对 Coder / Tester 是假话，
        # 换到文档场景时更是完全不适用。
        allowed = self.profile.write_permission_for(role) or \
            WRITE_PERMISSION.get(role, WRITE_PERMISSION["single"])
        # 续跑时把"上次为什么停、做到哪"告诉模型，否则它会从头重写一遍
        resume_note = ""
        if getattr(self, "pending_resume_note", ""):
            resume_note = f"\n\n## 续跑说明（重要）\n{self.pending_resume_note}\n"
        resume_note += self._project_note(task)
        if getattr(task, "human_hint", ""):
            resume_note += f"\n\n## 人工补充建议（优先遵守）\n{task.human_hint[:500]}\n"
        return profilemod.render_template(
            base,
            task_id=task.id,
            task_title=(task.title if task.instruction == task.title else
                        task.title + "\n- 任务指令: " + task.instruction),
            acceptance=acceptance,
            role=role,
            role_note=role_note,
            allowed_paths=", ".join(allowed),
            lessons=(ctxmod.lessons_for_role(self.lessons, role, keyword=task.title)
                     + self._blackboard_text()),
            resume_note=resume_note,
            hard_rules=self._hard_rules(role, allowed),
        )

    def _hard_rules(self, role: str, allowed: list[str]) -> str:
        """硬约束按场景生成。

        代码场景强调"不得放宽断言"，写作场景该强调的完全不同 ——
        所以规则本身是模板的一部分，这里只补"通用 + 角色"那几条。
        """
        return "\n".join([
            "0. 每次调用工具前，在 intent 里用一句中文说明你要做什么、为什么",
            "1. 接手大项目先用 search_project 定位，再读具体文件；不要整包读",
            "1. 只能操作工作区内的文件，路径越界会被拒绝",
            f"2. 你的角色是 {role}，可写路径: {self._allowed_text(allowed)}",
            "3. 不得为了让验收通过而放宽标准、删除检查项或绕过规则",
            "4. 每步只输出一个工具调用，完成后用 finish 收尾",
        ])

    def _compact(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """上下文压缩：把翻篇的轮次压成结构化摘要，而不是直接扔掉。

        借的是 MLA 的思路 —— 不是"超限了删中间"，而是用更紧凑的表示
        承载同样的信息。差别很实际：
            丢弃 → 模型不知道自己刚写过 src/a.py，可能重写一遍；
            压缩 → 它看到 "[3] write_file(src/a.py) → 已写入"，不会重复劳动。

        只在超限时触发：没超限就压缩等于白白丢细节。
        """
        cfgc = self.cfg["context"]
        limit = int(cfgc["max_context_chars"])
        # compact_at 此前是**死配置**（写在 config 里但从没被读），
        # 实际一直是"超过 max_context_chars 才压"。
        # 而 60000 字符 ≈ 20K token，一轮 12 步里前 9 步都在带这么重的
        # 上下文发请求 —— 费用近似平方级增长。现在按 70% 触发，
        # 并把目标降到 24K 字符（≈8K token）。
        trigger = limit * float(cfgc.get("compact_at", 0.7))
        keep = int(cfgc["keep_recent_turns"])
        if ctxmod.estimate_chars(messages) <= trigger:
            return messages
        compacted, dropped = ctxmod.compact_history(messages, keep_recent=keep)
        if dropped:
            cache = getattr(self, "_step_cache", None)
            if cache is not None:
                cache.clear()      # 原文被压成摘要，不能再回“内容已在上文”
            self.logger.info("compact", f"压缩 {dropped} 条历史为摘要",
                             task_id=getattr(self, "_current_task_id", ""))
        return compacted

    # ---------- 单轮执行 ----------

    def _parse_tool_call(self, content: str) -> dict[str, Any] | None:
        """从模型输出中提取工具调用 JSON；不是 JSON 则返回 None（视为纯文本）。"""
        text = content.strip()
        if text.startswith("```"):
            text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
            text = re.sub(r"```$", "", text).strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            match = TOOL_CALL_PATTERN.search(content)
            if not match:
                return None
            try:
                data = json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
        return data if isinstance(data, dict) and "tool" in data else None

    def _safe_args(self, raw: str) -> dict:
        """解析 function calling 的 arguments；坏 JSON 给空字典而非抛异常。

        模型偶尔会输出非 JSON 的 arguments，抛异常会让整轮崩掉；
        给空字典则工具会因缺参数报错，模型能看到错误并自我修正。
        """
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}

    def _emit(self, method: str, *args, **kwargs) -> None:
        """向过程展示器发一个事件。

        用 getattr 而不是逐个 if：展示器可能换成 HTML 或日志版本，
        这里不该知道它具体有哪些方法。展示器出错一律吞掉 ——
        可视化是锦上添花，不能反过来把任务搞挂。
        """
        if self.progress is None:
            return
        try:
            getattr(self.progress, method)(*args, **kwargs)
        except Exception:
            pass

    def _exec_and_record(self, tool_name: str, args: dict, ctx: ToolContext) -> str:
        """执行工具并把失败也转成可回灌的文本。

        工具报错不抛出，而是回给模型 —— 它看到错误才知道改哪里。
        """
        started = time.time()
        self._trace_item({"step": "tool", "tool": tool_name, "args": args,
                          "intent": str(args.get("intent", ""))[:500]})
        self.logger.info("plan", self._plan_text(tool_name, args),
                         task_id=getattr(getattr(self, "_current_task", None), "id", ""),
                         role=ctx.role)
        try:
            output = execute_tool(tool_name, args, ctx)
            failed = False
        except (ToolError, sandbox.SandboxError) as exc:
            self.guard.record_error(f"{tool_name}:{exc}"[:120])
            output = f"工具执行失败: {exc}"
            failed = True
        self._emit("tool_result", tool_name, output,
                   int((time.time() - started) * 1000), failed)
        self._trace_item({"step": "tool_result", "tool": tool_name, "args": args,
                          "intent": str(args.get("intent", ""))[:500],
                          "output": str(output)[:4000], "failed": failed,
                          "elapsed_ms": int((time.time() - started) * 1000)})
        return output

    def _append_official_tool_call(self, result, ctx: ToolContext) -> tuple[str, bool] | None:
        """处理官方 function calling 的 tool_calls —— **一轮内全部执行**。

        此前只取 tool_calls[0]：模型一次给 3 个 read_file 时另外两个被丢掉，
        只能下一轮再要，而下一轮要把整个历史重发一遍。
        合并执行后 3 次读文件只需 1 次往返（示例：12 步可降到 7~8 步）。

        finish 仍单独处理：它是终止信号，出现即收尾，不与其他调用混在一起。
        """
        calls = result.tool_calls
        if not calls:
            return None

        # 先记 assistant 消息，把本轮全部调用按 OpenAI 格式带回去，
        # 否则下一轮 history 里的 tool_calls 与 tool 消息对不上。
        self.history.append({
            "role": "assistant",
            "content": result.content or "",
            "tool_calls": [{
                "id": c["id"],
                "type": "function",
                "function": {"name": c["name"], "arguments": c["arguments"]},
            } for c in calls],
        })

        for call in calls:
            tool_name = call["name"]
            args = self._safe_args(call["arguments"])
            if tool_name == "finish":
                return str(args.get("summary", "")), True
            self._consume_self_proof(args)
            self._emit("tool_call", tool_name, args)
            shortcut = self._read_shortcut(ctx, tool_name, args)
            output = shortcut if shortcut is not None else \
                self._exec_and_record(tool_name, args, ctx)
            self._log_tool_call(tool_name, args, ctx, dup=instrument.is_dup(shortcut))
            self._record_activity(tool_name, args, output, ctx)
            self.history.append({"role": "tool", "tool_call_id": call["id"], "content": output})
        self._flush_soft_stop()  # 整批 tool_calls 回填完再注入软止损
        return None

    def _append_legacy_tool_call(self, call: dict, ctx: ToolContext) -> tuple[str, bool] | None:
        """处理"模型把 JSON 写在 content 里"的老格式。语义同上。"""
        tool_name = str(call.get("tool", ""))
        args = call.get("args", {}) or {}
        self.history.append({"role": "assistant",
                             "content": json.dumps(call, ensure_ascii=False)})
        if tool_name == "finish":
            return str(args.get("summary", "")), True

        self._consume_self_proof(args)
        self._emit("tool_call", tool_name, args)
        shortcut = self._read_shortcut(ctx, tool_name, args)
        output = shortcut if shortcut is not None else \
            self._exec_and_record(tool_name, args, ctx)
        self._log_tool_call(tool_name, args, ctx, dup=instrument.is_dup(shortcut))
        self._record_activity(tool_name, args, output, ctx)
        self.history.append({"role": "user", "content": f"[工具 {tool_name} 返回]\n{output}"})
        self._flush_soft_stop()
        return None

    def _call_model(self, task: Task, role: str = ""):
        """发起一次模型调用并记账。tools 按角色裁剪后带上 —— 走官方 function calling。"""
        # 节流：同一个 Key 连续打容易被限流。单 Agent 模式每步之间要跑工具
        # （测试几秒、写文件十几毫秒），天然有间隔；编排时任务间几乎无缝，
        # 于是"单对话体没问题、多对话体总失败"。这里补上间隔。
        throttle.wait_before_call(
            min_interval=float(self.cfg.get("model", {}).get("min_call_interval",
                                                            throttle.DEFAULT_MIN_INTERVAL)),
            had_failure=throttle.consecutive_failures() > 0)
        web_enabled = bool(self.cfg.get("web", {}).get("enabled", False))
        self.history = self._fit_call_budget(self.history)
        self.history = ctxmod.repair_history(self.history)
        max_out = int(self.model_cfg.get("max_output_tokens", 4096))
        prompt_estimate = max(1, TokenMeter.estimate_tokens("".join(
            str(i.get("content", "")) for i in self.history)))
        self._check_prebudget(prompt_estimate, max_out)
        started = time.time()
        try:
            result = llm.chat(
                messages=self.history,
                api_key=self.api_key,
                model=self.model_cfg["model"],
                base_url=self.model_cfg["base_url"],
                timeout=int(self.model_cfg.get("timeout_seconds", 120)),
                tools=tools_for_scenario(self.profile.name, role,
                                         web_enabled=web_enabled,
                                         allowed=self._profile_tools()),
                max_tokens=max_out,
                tool_choice=str(self.model_cfg.get("tool_choice", "auto")),
                max_total_backoff=float(
                    self.model_cfg.get("max_total_backoff_seconds", 60)),
            )
        except llm.LLMError:
            throttle.mark_failure()
            raise
        throttle.mark_success()
        self.guard.consume_tokens(
            result.total_tokens, task.id,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cached_tokens=result.cached_tokens,
        )
        self._log_llm_call(result, task, role,
                           elapsed_ms=int((time.time() - started) * 1000))
        # 软预警：别等撞墙才知道预算快没了
        warning = self.guard.pop_soft_warning()
        if warning:
            from ..ui import terminal as _ui
            _ui.warn(warning)
        return result

    def _profile_tools(self) -> set[str] | None:
        """场景 profile 声明的可用工具；None 表示不额外限制。

        profile.allowed_tools 此前是**死配置**（写在 profile 里从未接线），
        现在真正生效 —— 调研场景不该看见 write_file 这类代码工具。
        """
        if not self.profile:
            return None
        allowed = getattr(self.profile, "allowed_tools", None)
        return set(allowed) if allowed else None

    def _fit_call_budget(self, messages: list[dict[str, Any]]):
        """发请求前按 per_call_tokens 做最后一道裁剪。

        per_call_tokens 此前也是死配置（只写在 config 里，没人读）。
        这里只做"再压一次"：保留 system 与最近 2 条，其余压成摘要。
        压完仍超就照发 —— 硬截断会破坏 assistant.tool_calls 与 tool 消息的
        配对，那比多发几千 token 更危险。
        """
        budget = int(self.cfg.get("budget", {}).get("per_call_tokens", 0) or 0)
        if budget <= 0:
            return messages
        # schema 与协议开销没有精确字符数，按 500 token 预留
        estimated = ctxmod.estimate_chars(messages) // 3 + 500
        if estimated <= budget:
            return messages
        compacted, dropped = ctxmod.compact_history(messages, keep_recent=2)
        if dropped:
            cache = getattr(self, "_step_cache", None)
            if cache is not None:
                cache.clear()
            self.logger.info(
                "compact",
                f"单次调用预算超限（约 {estimated} > {budget} token），"
                f"压缩 {dropped} 条历史",
                task_id=getattr(self, "_current_task_id", ""))
        return compacted

    def _run_one_round(self, task: Task, ctx: ToolContext) -> tuple[str, bool]:
        """执行一轮：LLM ↔ 工具 循环。返回 (最终文本, 是否主动 finish)。"""
        self._begin_round(task, ctx); unparsed = 0
        while True:
            self._respect_control()
            self.guard.check_wall_clock()
            self.history = self._compact(self.history)
            result = self._call_model(task, ctx.role)
            self.guard.check_wall_clock()
            self._last_thinking = result.content or ""
            self._emit("thinking", result.content or "")
            if result.has_tool_calls:
                done = self._append_official_tool_call(result, ctx)
                if done:
                    return done
                finish = self._group_limit_finish()
                if finish:
                    return finish, False
                self._raise_if_round_abort()
                continue

            call = self._parse_tool_call(result.content)
            if call is not None:
                done = self._append_legacy_tool_call(call, ctx)
                if done:
                    return done
                finish = self._group_limit_finish()
                if finish:
                    return finish, False
                self._raise_if_round_abort()
                continue

            self.last_unparsed = (result.content or "")[:400]
            unparsed += 1
            if unparsed >= self.max_tool_steps:
                raise self._step_limit_exceeded()
            self.history.append({"role": "assistant", "content": result.content or ""})
            self.history.append({
                "role": "user",
                "content": "你没有给出可解析的工具调用。请只输出一个 JSON："
                           '{"tool": "工具名", "args": {...}}。'
                           "若任务未完成，继续用 write_file / run_tests；"
                           "确认完成后用 finish 收尾。",
            })
    def _step_limit_exceeded(self) -> BudgetExceeded:
        """单轮步数用尽的止损。
        必须抛结构化止损，而不是返回一句文本了事：返回文本时上层只看到
        "任务未完成"，用户不知道是步数不够还是做不出来，也就无从决定
        该拆任务还是加步数。
        reason 用独立的 step_limit，与 Ralph 轮次上限 max_rounds_exhausted 分开 ——
        两者可调的旋钮不同：这里是 MAX_TOOL_STEPS，那里是 guard.max_rounds。
        共用一个 reason 会把用户导向错误的配置项。
        """
        return BudgetExceeded(self.guard.abort(
            reason="step_limit",
            detail=(f"单轮工具步数上限 {self.max_tool_steps} 步已用尽仍未收尾"
                    f"（这是单轮步数上限，不是 Ralph 轮次上限 {self.guard.max_rounds}）"),
        ))
    # ---------- 对外入口 ----------
    def acquire_writer(self, role: str, task_id: str = "") -> None:
        """把写者令牌交给某个角色。
        显式化的意义：P1 串行时它几乎不会触发拒绝，但一旦以后有人改成并行，
        没有这层就会出现两个角色同时写 —— 写冲突造成的文件损坏极难复现。
        宁可现在多写一个方法，也不要将来查三天。
        """
        self.writer = role
        self.logger.info("writer", f"写者令牌 → {role}", task_id=task_id, role=role)
    def release_writer(self) -> None:
        self.writer = ""
        self.logger.info("writer", "写者令牌已释放")
    def _save_cost(self) -> None:
        """把成本汇总落盘，供 `--cost` 查询。
        per-call 明细只在进程内保留（够 A/B 对比用），
        落盘只存汇总 —— 明细会让文件随调用数线性膨胀，而绝大多数时候
        只需要"这次花了多少、命中多少"这两个数。
        """
        try:
            log_cfg = self.cfg.get("logging", {}) or {}
            out = Path(log_cfg.get("dir", "./.agent_logs")) / "cost_last.json"
            self.stats.save(out)
        except OSError:
            pass      # 记账失败不能影响任务本身
    def _execute_task(self, task: Task, role_override: str | None = None,
                      finalize: bool = True, verify: bool = True) -> RoundResult:
        if task.status == "pending":
            self.tasks.change_status(task.id, "in_progress")
        """执行一个 in_progress 任务；run_next / resume / 编排共用。"""
        # 每个任务开一段新预算。不重置的话，编排里 Planner 花掉一半，
        # Coder 就只剩一半 —— 任务还没做完就撞墙，
        # 而报错写的是"单任务上限"，让人以为整个项目只有这么点额度。
        if self._budget_task_id != task.id:
            self.guard.reset_task()
            self._budget_task_id = task.id
        # 日志归属：此前 _current_task_id 只被读取、从没被赋值，
        # 于是所有事件都挂在空任务名上，--cost / 时间线无法按任务归类。
        self._current_task_id = task.id
        # 场景按任务取，不是全局：同一个项目里可以既有代码任务又有写作任务。
        # 空串表示沿用全局配置，保证老任务文件不需要迁移。
        self.profile = profilemod.load_profile(
            self.root,
            task.profile or self.cfg.get("profile", profilemod.DEFAULT_PROFILE))
        ws = self.workspace_for(task)
        ws.mkdir(parents=True, exist_ok=True)
        self._ensure_skeleton(ws, self.profile)
        # 角色与可写路径都从"本任务的 profile"取：
        # 工具层此前只认静态 WRITE_PERMISSION，写作/调研的 docs/ 权限
        # 只写在 prompt 里，真实写作任务会在 write_file 被拒（实测踩到）。
        role = role_override or task.assignee or self.cfg.get("role", "single")
        allowed_writes = self.profile.write_permission_for(role) or \
            WRITE_PERMISSION.get(role, WRITE_PERMISSION["single"])
        ctx = ToolContext(
            workspace=ws,
            # 角色从任务读，不是全局配置：同一个项目里不同任务本就由不同角色执行。
            # 全局 role 只作缺省（任务没写 assignee 时）。
            role=role,
            allowed_write_paths=allowed_writes,
            cache=self.cache,
            externalize_threshold=int(self.cfg["context"]["externalize_threshold"]),
            sandbox_cfg=self.cfg["sandbox"],
            mcp_cfg=dict(self.cfg.get("mcp", {})),
            api_key=self.api_key,
            guard=self.guard,                      # 联网工具按次计费，必须接护栏
            web_cfg=dict(self.cfg["web"], base_url=self.model_cfg["base_url"]),
            task_store=self.tasks,                 # Planner 靠它追加子任务
            task_id=task.id,                       # 子任务挂在当前任务下
            writer="",                             # 占位，acquire 后回填
            single_writer=bool(self.cfg.get("writer", {}).get("single_writer", True)),
            # 固定小洞：默认开关来自 config.holes，本轮用过哪些记在 hole_state。
            holes_cfg=dict(self.cfg.get("holes") or {}),
            hole_state=holes.HoleState(),
            # 项目根：三层记忆（事件 / 轮次视图 / 分块）都挂在它下面。
            root=self.root,
        )
        self.last_ctx = ctx      # 便于诊断与测试：确认本轮用的是哪个角色
        # 验收命令里的洞（ENV_PREFIX / PY_INLINE）要与工具调用共用同一份状态，
        # 否则组合闭包只看得见工具、看不见验收 —— 等于留了半个口子。
        self._hole_state = ctx.hole_state
        # 必须先 acquire 再回填：原实现是"先构造 ctx（此时 self.writer 还是空串）、
        # 后 acquire"，于是 ctx.writer 永远是空串，
        # tools 里的并发写检查 `ctx.writer != ctx.role` 永远不成立 ——
        # 单一写者令牌形同虚设（注释里写的"一旦并行就拒绝"并不成立）。
        self.acquire_writer(ctx.role, task.id)
        ctx.writer = self.writer
        self.logger.info("round_start", f"开始执行: {task.title[:60]}",
                         task_id=task.id, role=ctx.role, workspace=str(ws))
        self._emit("start", task.id, task.title, ctx.role)
        started_at = time.time()
        self._current_task = task       # 软止损写快照时需要 task 对象
        aborted: dict[str, Any] | None = None
        summary = ""
        ok = False
        verify_output = ""
        self._round_rhythm = None
        try:
            pre_ok, pre_out = self._run_task_hook("pre_task", task, ws)
            if not pre_ok:
                raise BudgetExceeded(self.guard.abort(
                    "hook_failed", pre_out or "pre_task Hook 失败"))
            self.guard.next_round()
            summary, _finished = self._run_one_round(task, ctx)
            if verify:
                for cmd in (task.acceptance or {}).get("commands", []):
                    self._emit("verify", cmd)
                ok, verify_output = self._verify(task, ws)
                self._emit("verify_done", ok, verify_output)
            else:
                ok, verify_output = True, ""
            post_ok, post_out = self._run_task_hook("post_task", task, ws)
            if not post_ok:
                ok = False
                verify_output = (verify_output + "\n" + post_out).strip()
            # Reviewer 的独立验收：跑完命令还不够，必须真的审过 diff。
            # 只跑测试的话，Reviewer 和 Tester 就没区别了。
            if ok and ctx.role == "Reviewer":
                ok, extra = self._run_review(task, ws, verify_output)
                verify_output = extra
        except BudgetExceeded as exc:
            aborted = exc.payload
            tips = aborted.get("suggestions") or ["人工确认后决定继续或拆任务"]
            summary = (f"触发硬止损: {aborted['reason']}。"
                       f"下一步: {tips[0]}")
            passed, output = self._verify_after_abort(task, ws)
            # 预算/模型错误时验收已通过 → 收尾；步数/组数上限仍 blocked，
            # 因为那种情况可能只是"验收碰巧过了、活其实没做完"。
            if passed and aborted.get("reason") in ("budget_exceeded", "llm_error",
                                                     "self_proof_failed"):
                self._lesson_auto_finish(str(aborted.get("reason")))
                ok = True
                aborted = None
                verify_output = output
                summary = f"触发 {exc.payload.get('reason')} 但验收已通过，自动收尾"
            else:
                self._capture_snapshot(task, exc.payload.get("reason", "unknown"))
            self.logger.error("abort", f"{summary[:120]}",
                              task_id=task.id, role=ctx.role)
        except llm.LLMError as exc:
            aborted = self.guard.abort("llm_error", str(exc))
            summary = f"模型调用失败: {exc}"
            passed, output = self._verify_after_abort(task, ws)
            if passed:
                ok = True
                aborted = None
                verify_output = output
                summary = "模型调用失败，但验收已通过：按完成收尾"
            else:
                self._capture_snapshot(task, "llm_error")
            self.logger.error("llm_error", str(exc)[:200], task_id=task.id)
        except Exception as exc:      # noqa: BLE001 —— 兜底是刻意的，见下方注释
            # 为什么必须有这条：原来只捕获 BudgetExceeded 与 LLMError，
            # 工具层的 OSError（磁盘满 / 只读文件）、TypeError（模型把 args
            # 传成数组）、KeyError 等会直接冒泡；而 finally 只释放 writer，
            # **不改任务状态** —— 任务就永久卡在 in_progress，
            # next_pending() 再也拾不到它（实测确认），只能手工改 tasks.json。
            #
            # 兜底转 blocked 并记 last_error，既避免卡死，也让它可续跑。
            aborted = self.guard.abort("llm_error", f"未预期异常: {type(exc).__name__}: {exc}")
            summary = f"未预期异常: {type(exc).__name__}: {exc}"
            self._capture_snapshot(task, "llm_error")
            task.last_error = f"{type(exc).__name__}: {exc}"[:300]
            self.logger.error("unexpected", f"{type(exc).__name__}: {exc}",
                              task_id=task.id, role=ctx.role)
        finally:
            # 上下文清零：这一轮的消息历史不再带进下一轮
            self.history = []
            self._cleanup_ext(ctx)
            self.release_writer()
            warning = self.guard.pop_soft_warning()
            if warning:
                self._emit("note", warning)
            self._emit("end", ok, summary, self.guard.tokens_used,
                       self.guard.cost_yuan, time.time() - started_at)
            self.logger.info("round_end",
                             f"结束: ok={ok} token={self.guard.tokens_used}",
                             task_id=task.id, role=ctx.role)
            self._save_cost()
            self._write_memory(task, ok, aborted, verify_output,
                               int((time.time() - started_at) * 1000))
        if not finalize:
            # Planner 轮：不落最终状态。子任务的成败才是父任务的成败。
            return RoundResult(task.id, aborted is None, summary,
                               self.guard.rounds_used, self.guard.tokens_used,
                               aborted, verify_output)
        # 累计消耗：**所有**结束方式都要记，不只是 abort。
        # 原来只在 abort 分支累加，于是成功 / 验收失败的任务
        if not ok and "达到单轮 12 组动作上限" in summary:
            task.last_abort = "group_limit"
            self.tasks.save()
        self._finalize_task(task, ws, ok, aborted, summary, verify_output)
        repaired = self._auto_repair(task, ok, aborted, ctx.role)
        if repaired is not None:
            return repaired
        return RoundResult(task.id, ok, summary, self.guard.rounds_used,
                           self.guard.tokens_used, aborted, verify_output)
    def resume(self, task_id: str | None = None) -> RoundResult:
        """续跑一个因撞上限而停下的任务。必须由人工显式发起。
        为什么不能自动续：自动续等于 Agent 能给自己加预算，护栏就形同虚设。
        所以续跑只在这里提供入口，且每次都会新开一轮额度 ——
        用户看到累计花费后自己决定要不要继续。
        续跑 = 新一轮额度 + 上次的进度上下文。不是"接着上次的对话"，
        而是新开一轮，把"上次为什么停、做到哪"告诉模型。
        """
        if task_id:
            # 指定了 ID 却不可续时，要说清是"不存在"还是"不是撞上限而停" ——
            # 只说"没有可续任务"，用户会以为自己记错了 ID。
            try:
                target = self.tasks.get(task_id)
            except TaskError:
                return RoundResult("-", False, f"任务不存在: {task_id}", 0, 0)
            if not target.can_resume:
                # 把"为什么不能续"说全：状态 + 停止原因 + 最近的技术错误。
                # 少了任意一项，用户都只能看到一句干巴巴的"不可续跑"。
                why = f"当前状态 {target.status}"
                if target.last_abort:
                    why += f"，上次停止原因「{target.last_abort}」"
                else:
                    why += "，且没记录停止原因（可能是验收失败）"
                if target.last_error:
                    why += f"；最近一次技术错误：{target.last_error}"
                why += f"。可续的原因只有：{' / '.join(RESUMABLE_REASONS)}"
                return RoundResult("-", False, f"{task_id} 不可续跑：{why}", 0, 0)
            match = target
        else:
            candidates = self.tasks.resumable()
            if not candidates:
                # 有 blocked 任务却都不可续时，把它们的实际原因列出来 ——
                # 否则用户只看到"没有可续跑的"，不知道前面那个任务去哪了。
                blocked = [t for t in self.tasks.tasks if t.status == "blocked"]
                extra = ""
                if blocked:
                    extra = "；被阻塞的：" + "、".join(
                        f"{t.id}（{t.last_abort or '未记录原因'}）" for t in blocked[:5])
                return RoundResult(
                    "-", False,
                    f"没有可续跑的任务（可续原因只有 {' / '.join(RESUMABLE_REASONS)}）{extra}",
                    0, 0)
            match = candidates[0]
        if not match.last_abort and "12 组" in match.note:
            match.last_abort = "group_limit"
        from . import resume_support
        fast = resume_support.try_finish_from_verify(self, match)
        if fast is not None:
            return fast
        resume_support.prepare(self, match)
        return self._execute_task(match)
    def run_until_done(self, max_tasks: int = 10) -> list[RoundResult]:
        """连续推进，直到没有可开工任务或达到上限。"""
        results: list[RoundResult] = []
        for _ in range(max_tasks):
            try:
                result = self.run_next()
            except BudgetExceeded as exc:
                results.append(RoundResult("-", False, f"整体止损: {exc.payload['reason']}",
                                           self.guard.rounds_used, self.guard.tokens_used,
                                           exc.payload))
                break
            if result.task_id == "-":
                break
            results.append(result)
            if not result.ok:
                break  # 阻塞即停，交给人工处理，不盲目继续烧钱
        return results
