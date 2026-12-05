"""预算护栏：token / 轮次 / 连续同错 / 按次计费工具调用。

设计要点（v2.1 · B3）：abort 不是一句"任务失败"，必须给出
结构化原因 + 已完成项 + 待办 + 建议动作 + 可否续预算。
"""
from __future__ import annotations

import time

import json
from dataclasses import dataclass, field
from typing import Any


# 每种止损原因对应的"下一步能怎么办"。
# 覆盖原则：凡是代码里真的会 raise BudgetExceeded 的 reason 都必须在这里有条目，
# 否则建议会退化成兜底文案，用户拿到等于没拿到。
SUGGESTIONS: dict[str, list[str]] = {
    "budget_exceeded": ["提高 per_task_tokens", "缩小任务粒度", "换更便宜的模型"],
    "wall_clock_exceeded": ["缩小任务范围", "把任务拆成两轮", "调高 budget.max_wall_minutes"],
    "max_rounds_exhausted": ["提高 max_rounds", "把任务拆得更细", "换更强模型"],
    "repeated_error": ["人工介入修这个错", "改写任务描述（新建 revision）", "换更强模型"],
    "billed_calls_exceeded": ["减少联网调用", "提高 max_billed_calls"],
    "llm_error": ["检查网络与 API Key 是否有效", "确认账号余额", "稍后重试或换模型"],
    # 会话总账超支与单任务超支要区分：前者说明本次跑的东西太多，
    # 该停手看看是不是任务拆得不对；后者只是这一个任务太大。
    "session_budget_exceeded": ["本次会话跑的任务太多，先看看已完成的成果",
                                "拆小任务后重跑", "提高 max_session_tokens"],
    # step_limit 与 max_rounds_exhausted 必须分开：前者是"单轮 12 步工具调用"用尽，
    # 后者是"Ralph 8 轮外循环"用尽。两者可调的参数完全不同，
    # 共用一个 reason 会让建议指向错误的旋钮（去调 max_rounds，而该调 MAX_TOOL_STEPS）。
    # 止损建议要指向"下一步能做什么"，不能写现场已经做过的事 ——
    # 真实日志里 5 次 step_limit 的建议都是"让 Planner 先拆子任务"，
    # 而那次任务本来就是 Planner 拆过的，等于让人再拆一遍（误导）。
    "step_limit": ["把这一轮的目标收窄到一个具体动作（改一处 / 跑一次测试）",
                   "先看快照里的段序列，确认是哪类动作把 12 步吃完了",
                   "确实需要更多步时调高 MAX_TOOL_STEPS"],
    # v1.3 的两条独立原因：模型卡住与预算用尽是两回事，改法完全不同。
    "loop_detected": ["检查是否在反复读同一批文件（内容未变时不必重读）",
                      "把任务拆小，或换更强的模型",
                      "续跑时会带快照，从上次思考处继续"],
    "group_limit": ["把任务拆细，减少单轮动作组数",
                    "检查是否在重复读 / 重复验证",
                    "续跑时优先从快照继续"],
    "stalled": ["这一轮没有有效写入，先补人工指令再续跑",
                "不要在同一个坑里连续重读 / 重验",
                "把任务拆细，或换更强的模型"],
    # 软止损后模型交不出 target_file / change / evidence：问题在任务描述或
    # 报错信息不足，不在"再试一次"。
    "self_proof_failed": ["先看快照里的病历单与自证记录，确认报错是否准确",
                          "把目标文件与期望改动写进任务描述，再续跑",
                          "不要直接重跑同一实现（会再次空转）"],
    "verify_failed": ["先看黑板上的病历单（file:line / expected / actual）",
                      "针对那条报错局部修改（apply_patch），不要重写整个文件",
                      "不要只续跑重复同一实现"],
    # 回炉链熔断后不再自动重开：这是"到点就停"，不是"再试一次就能好"。
    "failed_hard": ["回炉已熔断（同一链 3 次），不要继续自动重试",
                    "先人工看 snapshot / 病历单，判断是任务描述问题还是实现问题",
                    "确需继续请新建任务并补充人工指令"],
    "stopped": ["任务已人工停止；确认方向后再续跑"],
    "hook_failed": ["检查 .harness/hooks/pre_task.* 的退出码与输出",
                    "修好 Hook 后再续跑；不要把 Hook 改成永远通过"],
    # 按钱止损：与 token 止损分开记，因为应对方式不同 ——
    # token 超支可能是任务大，费用超支更可能是输出太多（输出单价是输入 2 倍）。
    "cost_exceeded": ["减少大文件整文件重写，改用 apply_patch 局部修改",
                      "调高 budget.max_cost_yuan", "换更便宜的模型"],
}
DEFAULT_SUGGESTION = "人工介入"

# 会真正触发 BudgetExceeded 的原因，供自检与测试使用
ABORT_REASONS = tuple(SUGGESTIONS)


class BudgetExceeded(RuntimeError):
    """触发硬止损。payload 是可直接展示给用户的结构化结果。"""

    def __init__(self, payload: dict[str, Any]) -> None:
        super().__init__(payload.get("reason", "budget_exceeded"))
        self.payload = payload


@dataclass
class BudgetGuard:
    """累计消耗并在越界时抛 BudgetExceeded。

    为什么要分开记 prompt / completion：模型服务的输入输出单价不同（常见 1:2），
    而 Ralph 外循环会每轮重发 system prompt，多轮下来输入占比越来越高。
    只记一个总数就没法把 token 换算成钱，用户心里想的是"最多花多少"，不是"最多多少 token"。
    """
    per_task_tokens: int = 100000
    per_call_tokens: int = 8000
    max_rounds: int = 8
    max_tool_steps: int = 12
    stop_on_repeat_error: int = 3
    max_billed_calls: int = 100
    soft_warn_ratio: float = 0.8
    price_prompt_per_m: float = 1.0      # 元 / 百万 token
    price_completion_per_m: float = 2.0
    max_cost_yuan: float = 1.0
    max_session_tokens: int = 600000     # 一次会话总上限；0 = 不限
    max_wall_minutes: float = 30          # 单任务墙钟上限；0 = 不限

    tokens_used: int = 0
    session_tokens: int = 0              # 跨任务累计，不随 reset_task 清零
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    rounds_used: int = 0
    billed_calls: int = 0
    error_history: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    pending: list[str] = field(default_factory=list)
    last_error: str = ""
    warned: bool = False                 # 软预警只提示一次，不每轮刷屏
    task_started_at: float = field(default_factory=time.time)

    # ---------- 计价 ----------

    @property
    def cache_hit_ratio(self) -> float:
        """输入 token 里命中前缀缓存的比例（0~1）。

        没有输入时返回 0.0 而不是猜 —— 0 命中率本身就是重要信号。
        """
        if self.prompt_tokens <= 0:
            return 0.0
        return min(1.0, self.cached_tokens / self.prompt_tokens)

    @property
    def cost_yuan(self) -> float:
        """按输入输出差价换算的累计花费（元）。

        缓存命中的输入按一折计（与服务端计价一致）—— 否则明明命中 96%，
        账单上仍按全价算，`max_cost_yuan` 会提前误杀，`--cost` 的数字也对不上。
        """
        hit = min(self.cached_tokens, self.prompt_tokens)
        miss = max(0, self.prompt_tokens - hit)
        return (miss * self.price_prompt_per_m
                + hit * self.price_prompt_per_m * 0.1
                + self.completion_tokens * self.price_completion_per_m) / 1_000_000

    @property
    def usage_ratio(self) -> float:
        """已用预算占比，0~1+。"""
        if self.per_task_tokens <= 0:
            return 0.0
        return self.tokens_used / self.per_task_tokens

    def pop_soft_warning(self) -> str:
        """超过软预警线时返回提示文案（只提示一次），否则空串。

        为什么需要：只有撞墙才说，用户会像上一轮那样事后才发现已经用了 73%。
        提前提示，他才能在"继续"和"缩小任务"之间做选择。
        """
        if self.warned or self.usage_ratio < self.soft_warn_ratio:
            return ""
        self.warned = True
        remain = self.per_task_tokens - self.tokens_used
        return (f"预算已用 {self.usage_ratio:.0%}（{self.tokens_used}/{self.per_task_tokens}），"
                f"剩余 {remain} token（约 ¥{self.cost_yuan:.3f} 已花）。"
                f"剩余可能不足以跑完一轮，建议缩小任务粒度或调高 per_task_tokens")

    def reset_task(self) -> None:
        """为下一个任务开启一段新预算。

        为什么每个任务要有**独立**预算：多角色编排下 Planner / Coder /
        Tester / Reviewer 各自是一个任务。共用一个预算的话，Planner 花掉一半，
        Coder 就只剩一半 —— 任务还没做完就撞墙，而且报的"上限"让人以为
        是整个项目的额度。Ralph 的设计本就是"一个原子任务 = 一轮"，
        预算跟着任务走才对得上。

        task_started_at 重置：墙钟按任务算，不按会话累计。
        session_tokens 不清零：它是会话总账，用于 max_session_tokens 兜底，
        防止编排失控时无限开新任务烧钱。
        """
        self.tokens_used = 0
        self.task_started_at = time.time()
        self.cached_tokens = 0
        # prompt/completion 也必须清零：cost_yuan 是按它们算的。
        # 只清 tokens_used 会让"单任务费用上限"实际变成"整个会话费用上限"，
        # 第二个任务一开始就可能被上一任务的花费误杀。
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.rounds_used = 0
        self.billed_calls = 0
        self.error_history = []
        self.last_error = ""
        self.warned = False

    def consume_tokens(self, amount: int, task_id: str = "",
                       prompt_tokens: int = 0, completion_tokens: int = 0,
                       cached_tokens: int = 0) -> None:
        """累加 token；超过单任务上限即止损。

        prompt/completion 缺省时按总量推算，保证老调用点不会静默丢掉计价。
        """
        self.tokens_used += amount
        if prompt_tokens or completion_tokens:
            self.prompt_tokens += prompt_tokens
            self.completion_tokens += completion_tokens
        else:
            # 无法拆分时按 3:1 估（输入通常远大于输出），并在 report 里说明是估算
            self.prompt_tokens += int(amount * 0.75)
            self.completion_tokens += amount - int(amount * 0.75)

        self.session_tokens += amount
        # 命中数单独累计：有了它才能回答"前缀缓存到底命中了多少"。
        # 主流 harness 实测 96%，我们此前是 0 观测 —— 优化前后无法对比。
        self.cached_tokens += max(0, cached_tokens)
        # 会话总账：防编排失控。用独立 reason，别和单任务超支混为一谈 ——
        # 用户的应对完全不同（前者该拆任务，后者该停手检查）。
        if self.max_session_tokens > 0 and self.session_tokens > self.max_session_tokens:
            raise BudgetExceeded(self.abort(
                reason="session_budget_exceeded",
                detail=(f"本次会话 token 上限 {self.max_session_tokens}，"
                        f"已用 {self.session_tokens}"),
            ))

        if self.tokens_used > self.per_task_tokens:
            raise BudgetExceeded(self.abort(
                reason="budget_exceeded",
                detail=f"单任务 token 上限 {self.per_task_tokens}，已用 {self.tokens_used}",
            ))

        # 按钱止损。此前 max_cost_yuan 是**死配置** —— 写在 config 里，
        # 但只有 token 上限真的会拦。而输入/输出单价不同（输出贵一倍），
        # 同样的 token 数实际花费可能差很多，光看 token 拦不住钱。
        if self.max_cost_yuan > 0 and self.cost_yuan > self.max_cost_yuan:
            raise BudgetExceeded(self.abort(
                reason="cost_exceeded",
                detail=(f"单任务费用上限 ¥{self.max_cost_yuan}，"
                        f"已花 ≈¥{self.cost_yuan:.4f}"
                        f"（输入 {self.prompt_tokens} / 输出 {self.completion_tokens} token）"),
            ))

    def consume_call(self, count: int = 1) -> None:
        """按次计费的外部调用（如联网检索类接口）单独计数 —— 它们不消耗 token 但消耗钱。"""
        self.billed_calls += count
        if self.billed_calls > self.max_billed_calls:
            raise BudgetExceeded(self.abort(
                reason="billed_calls_exceeded",
                detail=f"按次计费调用上限 {self.max_billed_calls}，已用 {self.billed_calls}",
            ))

    def check_wall_clock(self) -> None:
        """墙钟主顶：单任务跑太久就熔断，钱顶只兜底（CHG-27）。"""
        if self.max_wall_minutes <= 0:
            return
        spent = time.time() - self.task_started_at
        if spent > self.max_wall_minutes * 60:
            raise BudgetExceeded(self.abort(
                "wall_clock_exceeded",
                detail=(f"单任务墙钟上限 {self.max_wall_minutes:g} 分钟，"
                        f"已跑 {spent / 60:.2f} 分钟")))

    def next_round(self) -> int:
        """进入下一轮；超过轮次上限即止损。"""
        self.check_wall_clock()
        self.rounds_used += 1
        if self.rounds_used > self.max_rounds:
            raise BudgetExceeded(self.abort(
                reason="max_rounds_exhausted",
                detail=f"轮次上限 {self.max_rounds}",
            ))
        return self.rounds_used

    def record_error(self, signature: str) -> None:
        """记录错误签名；连续相同错误达到阈值即止损。"""
        self.error_history.append(signature)
        self.last_error = signature
        tail = self.error_history[-self.stop_on_repeat_error:]
        if len(tail) == self.stop_on_repeat_error and len(set(tail)) == 1:
            raise BudgetExceeded(self.abort(
                reason="repeated_error",
                detail=f"连续 {self.stop_on_repeat_error} 次相同错误: {signature}",
            ))

    def record_success(self, task_id: str) -> None:
        """记录一个已完成的任务 ID。"""
        if task_id and task_id not in self.completed:
            self.completed.append(task_id)

    def suggestions_for(self, reason: str) -> list[str]:
        """按原因生成建议；未登记的原因给兜底文案，不给空列表。"""
        return list(SUGGESTIONS.get(reason, [DEFAULT_SUGGESTION]))

    def abort(self, reason: str, detail: str = "") -> dict[str, Any]:
        """生成结构化 abort 结果（v2.1 · B3）。"""
        suggestions = self.suggestions_for(reason)

        return {
            "aborted": True,
            "reason": reason,
            "detail": detail,
            "rounds_used": self.rounds_used,
            "tokens_used": self.tokens_used,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_yuan": round(self.cost_yuan, 4),
            "billed_calls": self.billed_calls,
            "completed": list(self.completed),
            "pending": list(self.pending),
            "last_error": self.last_error,
            "suggestions": suggestions,
            "can_continue": True,
        }

    def report(self) -> str:
        """给终端看的一行摘要。token 与钱都给 —— 用户关心的是钱。"""
        # 命中率单独给：它是"同样的钱能多跑几倍"的直接指标。
        # 主流 harness 实测 96%，我们此前无从观测；现在每次收尾都能看见，
        # prompt 分层那一刀到底有没有效果，用数字说话。
        hit = f" 缓存命中 {self.cache_hit_ratio:.0%}" if self.prompt_tokens else ""
        return (f"轮次 {self.rounds_used} | token {self.tokens_used}/{self.per_task_tokens} "
                f"({self.usage_ratio:.0%}) | ≈¥{self.cost_yuan:.3f} | "
                f"按次调用 {self.billed_calls} | 完成 {len(self.completed)}{hit}")

    def to_json(self) -> str:
        """结构化输出，便于落地到 progress.md 或日志。"""
        return json.dumps(self.abort("manual_report", "手动查询"), ensure_ascii=False, indent=2)
