"""计费系统：把"钱花在哪"变成可查询、可对比的数字。

为什么单独成模块：
    护栏（guard）管的是"什么时候停"，它需要的是极简的累计量；
    而"钱花在哪一步、缓存命中多少、A/B 谁更省"是另一回事 ——
    那是**观测**需求，不是止损需求。塞进 guard 会让它同时承担两种职责。

能回答的问题：
    1. 这次任务总共花了多少？（分输入/输出，输出单价是输入 2 倍）
    2. 前缀缓存命中了多少？（主流 harness 实测 96%，我们此前是 0 观测）
    3. 哪一步最贵？（per-call 明细按 token 排序）
    4. 优化前后谁更省？（两组 stats 直接对比）
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class CallCost:
    """一次模型调用的成本明细。"""
    seq: int = 0
    role: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0
    # CHG-34：per-call 时间戳与耗时。没有它，"省了多少秒"只能是估算；
    # 有它才能在 --cost 里给出四项 A/B 对照（轮数 / token / 命中率 / 耗时）。
    ts: float = 0.0
    elapsed_ms: int = 0
    round_no: int = 0

    def __post_init__(self) -> None:
        if not self.total_tokens:
            self.total_tokens = self.prompt_tokens + self.completion_tokens

    @property
    def hit_ratio(self) -> float:
        """缓存命中率。分母为 0 时给 0，不假装 100%。"""
        if self.prompt_tokens <= 0:
            return 0.0
        return min(1.0, self.cached_tokens / self.prompt_tokens)

    def cost(self, price_in: float = 1.0, price_out: float = 2.0) -> float:
        """本次调用花费。缓存命中部分按原价的一折计（服务端行为）。"""
        hit = min(self.cached_tokens, self.prompt_tokens)
        miss = max(0, self.prompt_tokens - hit)
        return (miss * price_in + hit * price_in * 0.1
                + self.completion_tokens * price_out) / 1_000_000


@dataclass
class CostStats:
    """一组调用的成本汇总。"""
    calls: list[CallCost] = field(default_factory=list)
    price_in: float = 1.0
    price_out: float = 2.0

    def add(self, call: CallCost) -> CallCost:
        call.seq = len(self.calls) + 1
        self.calls.append(call)
        return call

    @property
    def prompt_tokens(self) -> int:
        return sum(c.prompt_tokens for c in self.calls)

    @property
    def completion_tokens(self) -> int:
        return sum(c.completion_tokens for c in self.calls)

    @property
    def cached_tokens(self) -> int:
        return sum(c.cached_tokens for c in self.calls)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def cost_yuan(self) -> float:
        return sum(c.cost(self.price_in, self.price_out) for c in self.calls)

    @property
    def hit_ratio(self) -> float:
        """整体命中率：按总量算，不是各次命中率的平均。

        平均值会被小调用拉平 —— 一次 100 token 全命中和一次 20000 全未命中，
        平均是 50%，但真实的钱是按 20000 未命中付的。
        """
        if self.prompt_tokens <= 0:
            return 0.0
        return min(1.0, self.cached_tokens / self.prompt_tokens)

    @property
    def per_million(self) -> float:
        """每百万 token 的实际单价 —— 这是最能说明效率的指标。

        主流 harness 实测约 ¥0.11/M；命中率越高这个数越低。
        """
        if self.total_tokens <= 0:
            return 0.0
        return self.cost_yuan / (self.total_tokens / 1_000_000)

    def top_calls(self, n: int = 3) -> list[CallCost]:
        """最贵的几次调用 —— 优化该从这几刀下手。"""
        return sorted(self.calls, key=lambda c: c.total_tokens, reverse=True)[:n]

    @property
    def wall_ms(self) -> int:
        """墙钟耗时：所有 per-call 耗时之和（不含工具执行时间）。"""
        return sum(int(c.elapsed_ms or 0) for c in self.calls)

    @property
    def llm_rounds(self) -> int:
        """涉及了多少轮（按 per-call 的 round_no 去重）。"""
        rounds = {c.round_no for c in self.calls if c.round_no}
        return len(rounds)

    def ab_report(self) -> str:
        """A/B 四项对照（CHG-34）：轮数 / token / 命中率 / 耗时。

        这四项是与施工单约定的固定口径 —— 别的数字（比如 20.4×）都是
        构造叠加值，不能拿来做承诺；只有这四项能从真实日志里读出来。
        """
        seconds = self.wall_ms / 1000
        return (f"A/B 观测 轮数 {self.llm_rounds} | token {self.total_tokens} | "
                f"命中 {self.hit_ratio:.0%}（{self.cached_tokens}） | "
                f"LLM 耗时 {seconds:.1f}s")

    def report(self) -> str:
        """人读的摘要。"""
        lines = [
            f"调用次数      {len(self.calls)}",
            f"token         {self.total_tokens}"
            f"（输入 {self.prompt_tokens} / 输出 {self.completion_tokens}）",
            f"缓存命中      {self.hit_ratio:.0%}（{self.cached_tokens} token）",
            f"花费          ≈¥{self.cost_yuan:.4f}",
            f"每百万单价    ¥{self.per_million:.3f}",
            f"LLM 耗时      {self.wall_ms / 1000:.1f}s（{self.llm_rounds} 轮）",
        ]
        top = self.top_calls()
        if top:
            lines.append("最贵的调用    " + "、".join(
                f"#{c.seq}({c.role or '-'}) {c.total_tokens}t" for c in top))
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "calls": len(self.calls),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cached_tokens": self.cached_tokens,
            "total_tokens": self.total_tokens,
            "cost_yuan": round(self.cost_yuan, 6),
            "hit_ratio": round(self.hit_ratio, 4),
            "per_million": round(self.per_million, 4),
            "wall_ms": self.wall_ms,
            "llm_rounds": self.llm_rounds,
        }

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
                        encoding="utf-8")
        return path


def compare(before: CostStats, after: CostStats) -> str:
    """A/B 对比。这是判断"优化到底有没有用"的唯一可靠方式。"""
    def pct(new: float, old: float) -> str:
        if old == 0:
            return "n/a"
        return f"{(new / old - 1) * 100:+.0f}%"

    return "\n".join([
        f"{'':<12}{'优化前':>12}{'优化后':>12}{'变化':>10}",
        f"{'token':<12}{before.total_tokens:>12}{after.total_tokens:>12}"
        f"{pct(after.total_tokens, before.total_tokens):>10}",
        f"{'花费(元)':<12}{before.cost_yuan:>12.4f}{after.cost_yuan:>12.4f}"
        f"{pct(after.cost_yuan, before.cost_yuan):>10}",
        f"{'命中率':<12}{before.hit_ratio:>11.0%}{after.hit_ratio:>12.0%}"
        f"{pct(after.hit_ratio, before.hit_ratio):>10}",
        f"{'每百万单价':<12}{before.per_million:>12.3f}{after.per_million:>12.3f}"
        f"{pct(after.per_million, before.per_million):>10}",
    ])
