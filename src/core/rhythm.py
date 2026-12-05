"""执行节奏：按“动作类别”分组，而不是数固定步数。

v1.3 的核心修正（R2）：
- 步数只是钱与上下文的代理指标。T-003 的 5 次 step_limit 都发生在预算内，
  每次手动续跑又重发完整历史，累计反而多烧 4 倍。
- 改成数“换挡次数”：READ/WRITE/VERIFY/FINISH/PLAN/CLEAN 同类连续调用
  算一组，组满 12 次或类别变化就换组。
- 两条自带收尾的路径：
    loop_detected：连续 3 组全满且同类（36 次）→ 强制结束；
    group_limit  ：12 组用尽 → 强制结束。
- 预算仍按真实 token 结算；组数只是行为仪表，不是计费单位。

step_cache（v1.3 暗礁二）：
    一轮内“同一工具 + 同一参数 + 同一内容哈希 + success”只回一次全文，
    后续回“内容已在上文”。READ_MISS 必须计次，不能靠 missing 指纹免检。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from .tools import classify

GROUP_SIZE = 12
MAX_GROUPS = 12
# 窗口：G12 之后只认"最近 8 组有没有有效写入"，不再靠放宽组数。
STALL_WINDOW = 8
# 主刹车：连续这么多组没有有效写入就判 stalled（v1.9 修订：主刹车是它，
# loop_detected 退回保险丝）。8 是构造值，上线前用真实日志标定。
STALL_DRY_GROUPS = 8
# CHG-27：回归口径以「步」为准——连续 8 步没有有效写入就该判 stalled。
STALL_DRY_STEPS = 8
LOOP_GROUPS = 3


@dataclass
class Segment:
    """一段同类动作。writes 记这段里有多少次**有效**写入（+N>0 或 -M>0）。"""
    kind: str
    count: int = 0
    writes: int = 0

    @property
    def full(self) -> bool:
        return self.count >= GROUP_SIZE


@dataclass
class RoundRhythm:
    """一轮内的分组计数器。纯逻辑，不碰模型与文件。"""
    groups: list[Segment] = field(default_factory=list)
    calls: int = 0
    effective_writes: int = 0
    # 连续"零有效写入"的组数：stalled 主刹车用它，而不是只数总组数。
    dry_groups: int = 0
    dry_steps: int = 0
    _last_full_kind: str = ""
    _consecutive_full_same: int = 0

    @property
    def current(self) -> Segment | None:
        return self.groups[-1] if self.groups else None

    def record(self, tool_name: str, effective_write: bool = False) -> str | None:
        """记录一次工具调用；返回 abort reason 或 None。"""
        kind = classify(tool_name)
        self.calls += 1
        if effective_write:
            self.effective_writes += 1
            self.dry_steps = 0
        else:
            self.dry_steps += 1

        current = self.current
        if current is None or current.kind != kind or current.full:
            if current is not None and current.full:
                self._note_full(current)
            elif current is not None:
                # 没满就换挡 = 连续全满序列中断
                self._last_full_kind = ""
                self._consecutive_full_same = 0
            limit = self._limit_reason()
            if limit:
                return limit
            self.groups.append(Segment(kind))

        self.current.count += 1
        if effective_write:
            self.current.writes += 1

        # 回归口径（CHG-27）：连续 8 步目标文件零改动 → stalled，
        # 不再等"8 个满组（96 次）"；这样 seq 87–94 的 8 步空转会被抓住。
        if not effective_write and self.dry_steps >= STALL_DRY_STEPS:
            return "stalled"

        if self.current.full:
            # 组刚满：保险丝（36 次同类）优先，其次才是主刹车 stalled。
            if self._last_full_kind == kind:
                self._consecutive_full_same += 1
            else:
                self._last_full_kind = kind
                self._consecutive_full_same = 1
            if (self._consecutive_full_same >= LOOP_GROUPS
                    and self.effective_writes > 0):
                return "loop_detected"
            # 记录"连续零写入组"：有有效写入就清零。
            if self.current.writes > 0:
                self.dry_groups = 0
            else:
                self.dry_groups += 1
            if self.dry_groups >= STALL_DRY_GROUPS:
                return "stalled"
            return self._limit_reason()
        return None

    def _limit_reason(self) -> str | None:
        """CHG-19：守住 12 组，但**认有效写入**而不是认组数。

        G12 触发时看最近 STALL_WINDOW 组：只要窗口里有 +N>0 / -M>0 的
        有效写入，就转 allow_continue（健康长任务不该被组数掐在 43%）；
        连续一个窗口都没有有效写入才判 stalled 提前收尾。

        判据必须认有效写入而不是 WRITE 类：空内容写入（+0 -0）能刷换挡，
        用它当"还在干活"的证据等于给空转开后门。
        """
        if len(self.groups) < MAX_GROUPS:
            return None
        window = self.groups[-STALL_WINDOW:]
        if any(segment.writes > 0 for segment in window):
            return None
        return "stalled"

    def _note_full(self, segment: Segment) -> None:
        """旧组已满且新组要开始时调用（保留接口，便于以后扩展统计）。"""
        if segment.kind != self._last_full_kind:
            self._last_full_kind = ""
            self._consecutive_full_same = 0

    def sequence(self) -> str:
        """给快照用的段序列，如 `G01 READ×12 → G02 VERIFY×1`。"""
        return " → ".join(
            f"G{index:02d} {seg.kind}×{seg.count}"
            for index, seg in enumerate(self.groups, 1)
        ) or "（尚无工具调用）"

    def longest_same_run(self) -> int:
        """最长连续同类组的组数。"""
        best = run = 0
        last = ""
        for seg in self.groups:
            if seg.count < GROUP_SIZE:
                run = 0
                last = ""
                continue
            if seg.kind == last:
                run += 1
            else:
                run = 1
                last = seg.kind
            best = max(best, run)
        return best


class StepCache:
    """一轮内按内容哈希判重；随轮重置，不跨轮。"""

    def __init__(self) -> None:
        self._seen: set[tuple[str, str, str, str]] = set()
        self._misses: set[tuple[str, str, str, str]] = set()

    def clear(self) -> None:
        """历史被压缩 / 修复后，先前“内容在上文”的判断不再成立。"""
        self._seen.clear()

    @staticmethod
    def canonical(args: dict | None) -> str:
        return json.dumps(args or {}, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    def check(self, tool: str, args: dict | None, digest: str,
              status: str) -> str | None:
        """成功且已见过 → 返回短提示；否则记录并返回 None。

        READ_MISS 不返回 None：它必须被计次并回明确错误，不能因为
        args + missing 指纹一致就“免检”无限重试。
        """
        key = (tool, self.canonical(args), digest, status)
        if status == "success":
            if key in self._seen:
                return "内容已在上文（指纹未变，无需重读）。"
            self._seen.add(key)
            return None
        if status == "missing":
            self._misses.add(key)
            return "路径不存在，请核对后再读。"
        return None

    @property
    def misses(self) -> int:
        return len(self._misses)


def content_hash(path: Path) -> str:
    """文件内容哈希；读不了返回 missing 标记，不抛异常。"""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"


def read_target(workspace: Path, rel: str) -> Path:
    """把 read_file 的 path 解析成真实文件路径（含外置缓存绝对路径）。"""
    target = Path(rel)
    if not target.is_absolute():
        target = workspace / rel
    return target
