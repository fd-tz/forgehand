"""经验库 lessons.md：规则层 / 事件层分离（CHG-17）。

为什么必须分层：
    此前 27 条里约 25 条是"止损流水"（单轮步数耗尽、预算耗尽……），
    去重后只剩约 5 种口号，hits 最高的那条是"下次先跑最小复现"重复 15 次。
    hits 高只代表同一个坑踩得多，不代表规则对 —— 它学到的是 imprint，
    不是 credit assignment。把这些流水每轮塞进 prompt，既费 token 又稀释真规则。

两层各自负责什么：
    规则层（rule） 人工注入 / 验证过的通用规则，常驻、带权重、可 retired。
                   进 prompt，但最多 3 条 / 400 字（强规则由代码兜底，不靠它）。
    事件层（event）止损流水。**不进 prompt**，只喂快照和统计（--logs / 自检）。

写入去重按 (类型, 归一化触发条件, 规则文本) 三元组：重复只 +1 hits，
不再新增一行。触发条件存"可匹配模式"而不是任务标题 —— 标题几乎不重复，
拿它当键等于没去重。
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, replace
from pathlib import Path

HEADER = ("# lessons.md —— 经验库\n\n"
          "两层：[规则层 rule 进 prompt / 事件层 event 只做统计]\n"
          "格式：[类型 | 触发条件 | 下次规则] · layer · status · evidence · hits\n")
# 这些是模型最爱写的"废话规则"：不指向具体动作，还会污染后续 Prompt。
BAD_RULE_MARKERS = (
    "下次先确认网络与 Key 再开工",
    "检查网络与 API Key",
    "人工介入修这个错",
    "人工介入",
    "下次先跑最小复现再改实现",
)
# 经验库不是日志：规则层永远保留，事件层只留最近这些条。
MAX_LESSONS = 40
MAX_RULES_IN_PROMPT = 3
MAX_RULE_CHARS = 400
HUMAN_MARKER = "人工注入"

# 强规则的代码兜底（CHG-17 的"用代码强制更稳"）：
# 这几条不依赖模型记性 —— linter 与工具层已经会拦，写进 prompt 只是提醒。
DEFAULT_RULES = (
    "禁止 assert True / 恒真断言；每个测试都要断言具体的输出值",
    "改代码用 apply_patch 局部修改，不要整文件重写",
    "验收红先看病历单的 file:line / expected / actual，再动手",
)

LAYER_RULE = "rule"
LAYER_EVENT = "event"
STATUS_ACTIVE = "active"
STATUS_RETIRED = "retired"


def _normalize(text: str) -> str:
    """归一化触发条件：去空白、去标点，只留可匹配的模式。"""
    return re.sub(r"\s+", "", str(text or "")).lower()


@dataclass
class Lesson:
    """一条经验。"""
    kind: str
    trigger: str
    rule: str
    evidence: str = ""
    hits: int = 1
    layer: str = LAYER_EVENT
    status: str = STATUS_ACTIVE

    def __post_init__(self) -> None:
        # 人工注入的条目默认就是规则层：否则它会被当成流水，下一轮清掉。
        if HUMAN_MARKER in str(self.evidence or "") and self.layer == LAYER_EVENT:
            self.layer = LAYER_RULE

    def to_line(self) -> str:
        base = f"- [{self.kind} | {self.trigger} | {self.rule}]"
        if self.layer != LAYER_EVENT:
            base += f" · layer: {self.layer}"
        if self.status != STATUS_ACTIVE:
            base += f" · status: {self.status}"
        if self.evidence:
            base += f"  · evidence: {self.evidence}"
        if self.hits > 1:
            base += f"  · hits: {self.hits}"
        return base

    @classmethod
    def from_line(cls, line: str) -> "Lesson | None":
        match = re.match(r"- \[(.*?) \| (.*?) \| (.*?)\](.*)$", line.strip())
        if not match:
            return None
        kind, trigger, rule, rest = match.groups()
        evidence = ""
        if "evidence:" in rest:
            evidence = rest.split("evidence:", 1)[1].split("·")[0].strip()
        hits = 1
        if "hits:" in rest:
            try:
                hits = int(rest.split("hits:", 1)[1].strip())
            except ValueError:
                hits = 1
        layer = LAYER_EVENT
        if "layer:" in rest:
            layer = rest.split("layer:", 1)[1].split("·")[0].strip() or LAYER_EVENT
        elif HUMAN_MARKER in evidence:
            layer = LAYER_RULE       # 兼容旧文件：人工注入的条目本来就是规则
        status = STATUS_ACTIVE
        if "status:" in rest:
            status = rest.split("status:", 1)[1].split("·")[0].strip() or STATUS_ACTIVE
        return cls(kind.strip(), trigger.strip(), rule.strip(), evidence, hits,
                   layer, status)

    @property
    def is_rule(self) -> bool:
        return self.layer == LAYER_RULE and self.status == STATUS_ACTIVE


class LessonStore:
    """经验库的读写。"""

    def __init__(self, path: Path, dedup_threshold: float = 0.82) -> None:
        self.path = Path(path)
        self.threshold = dedup_threshold
        if not self.path.is_file():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(HEADER, encoding="utf-8")

    def all(self) -> list[Lesson]:
        """读取全部条目。"""
        out: list[Lesson] = []
        try:
            text = self.path.read_text(encoding="utf-8")
        except OSError:
            return out
        for line in text.splitlines():
            lesson = Lesson.from_line(line)
            if lesson:
                out.append(lesson)
        return out

    def rules(self) -> list[Lesson]:
        """规则层：常驻、可 retired；只有这些进 prompt。"""
        return [item for item in self.all() if item.is_rule]

    def events(self, limit: int = 20) -> list[Lesson]:
        """事件层：止损流水，只喂快照 / 统计，不进 prompt。"""
        return [item for item in self.all() if item.layer != LAYER_RULE][-limit:]

    def append(self, lesson: Lesson) -> bool:
        """写入一条；三元组重复时只 +1 hits。返回是否新增。"""
        if any(marker in lesson.rule for marker in BAD_RULE_MARKERS):
            return False
        lessons = self.all()
        key = (lesson.kind, _normalize(lesson.trigger), _normalize(lesson.rule))
        for existing in lessons:
            if (existing.kind, _normalize(existing.trigger),
                    _normalize(existing.rule)) == key:
                existing.hits += max(1, lesson.hits)
                self._rewrite(lessons)
                return False
            # 近义归并只对事件层做：规则层是人工拍板的，不该被相似度合并掉。
            if lesson.layer == LAYER_EVENT and existing.layer == LAYER_EVENT:
                ratio = difflib.SequenceMatcher(
                    None, f"{existing.kind}{existing.trigger}",
                    f"{lesson.kind}{lesson.trigger}").ratio()
                if ratio >= self.threshold:
                    existing.hits += 1
                    self._rewrite(lessons)
                    return False
        lessons.append(lesson)
        self._rewrite(lessons)
        return True

    def add_rule(self, rule: str, trigger: str = "人工注入",
                 kind: str = "manual") -> bool:
        """人工注入一条规则（永久保留，除非被 retire）。"""
        return self.append(Lesson(kind=kind, trigger=trigger, rule=rule,
                                  evidence=HUMAN_MARKER, layer=LAYER_RULE))

    def retire(self, rule_text: str) -> int:
        """机制修复后把规则标 retired：不再进上下文，但保留审计痕迹。"""
        lessons = self.all()
        changed = 0
        for index, item in enumerate(lessons):
            if item.is_rule and _normalize(rule_text) in _normalize(item.rule):
                lessons[index] = replace(item, status=STATUS_RETIRED)
                changed += 1
        if changed:
            self._rewrite(lessons)
        return changed

    def _trim(self, lessons: list[Lesson]) -> list[Lesson]:
        """规则层永远保留；事件层只留最近 MAX_LESSONS 条。"""
        rules = [item for item in lessons if item.layer == LAYER_RULE]
        events = [item for item in lessons if item.layer != LAYER_RULE]
        return rules + events[-MAX_LESSONS:]

    def _rewrite(self, lessons: list[Lesson]) -> None:
        body = "\n".join(item.to_line() for item in self._trim(lessons))
        self.path.write_text(f"{HEADER}\n{body}\n", encoding="utf-8")

    def read_recent(self, limit: int = 10) -> list[Lesson]:
        """读最近 N 条（列表末尾为最新）。"""
        return self.all()[-limit:]

    def read_by_tag(self, keyword: str, limit: int = 3) -> list[Lesson]:
        """按关键词命中，最多返回 limit 条。"""
        hits = [item for item in self.all()
                if keyword.lower() in (item.kind + item.trigger).lower()]
        return hits[-limit:]

    def context_block(self, keyword: str = "", recent: int = 10,
                      by_tag: int = 3) -> str:
        """拼成可塞进 prompt 的文本块：**只放规则层**，最多 3 条 / 400 字。

        强规则（禁 assert 常量等）由 linter 与工具层兜底，这里只是提醒；
        所以宁可少放，也不要把止损流水灌进去。
        """
        picked: list[str] = []
        # 人工注入 / 验证过的规则优先占位，再拿强规则补足 ——
        # 反过来（先塞默认规则）会让用户自己写的规则永远排在第 4 条被截掉。
        for item in self.rules():
            if item.rule not in picked:
                picked.append(item.rule)
        if keyword:
            for item in self.read_by_tag(keyword, by_tag):
                if item.is_rule and item.rule not in picked:
                    picked.append(item.rule)
        for rule in DEFAULT_RULES:
            if len(picked) >= MAX_RULES_IN_PROMPT:
                break
            if rule not in picked:
                picked.append(rule)
        if not picked:
            return "（暂无历史经验）"
        lines = picked[:MAX_RULES_IN_PROMPT]
        joined = "\n".join(f"- {line}" for line in lines)
        return joined if len(joined) <= MAX_RULE_CHARS else joined[:MAX_RULE_CHARS] + "\n…"
