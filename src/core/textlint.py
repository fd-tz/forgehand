"""文字 lint：查 AI 写作里最常见的两类垃圾。

与 ailint（代码垃圾：del-then-assign、空推导式）并列，但检查的是 .md/.txt：

1. **车轱辘话**：同一句话（忽略空白与标点）在文档里出现两次以上。
   AI 很爱在每节结尾把同一句结论换个标点再说一遍。
2. **套话/填充句**：值得注意的是、综上所述、众所周知、首先/其次/最后…
   单次出现不算错，但密度过高说明内容空心。

为什么不用模型判断：这是确定性检查，能用规则做的就别花 token；
而且模型自己就是"车轱辘话"的生产者，让它自查并不可靠。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# 只查这些扩展名；代码文件交给 ailint / ruff
TEXT_SUFFIXES = {".md", ".txt", ".rst"}

SKIP_DIRS = {".git", ".agent_cache", ".worktrees", "__pycache__",
             "node_modules", ".venv", "venv", ".harness"}

# 句子切分：中英文句末标点与换行
SENTENCE_RE = re.compile(r"[^。！？!?；;\n]+[。！？!?；;]?")

# 单句最短长度：太短的句子（"好的。"）重复不算问题
MIN_SENTENCE_CHARS = 15
# 同一句出现几次才算车轱辘
DUP_THRESHOLD = 2

# 套话密度阈值：每 1000 字超过这个数就提示
FILLER_PER_1000 = 4
FILLER_PHRASES = (
    "值得注意的是", "值得一提的是", "综上所述", "总而言之", "总的来说",
    "众所周知", "不难发现", "显而易见", "毋庸置疑", "毫无疑问",
    "在当今社会", "随着时代的发展", "随着科技的进步", "在这个时代",
)


@dataclass
class TextFinding:
    """一条文字问题。"""
    path: str
    line: int
    code: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line} [{self.code}] {self.message}"


def _normalize(text: str) -> str:
    """忽略空白与常见标点后再比较 —— 换个标点不算新句子。"""
    return re.sub(r"[\s，。！？、；：,.!?;:—…\"'“”‘’（）()《》]+", "", text)


def _line_of(text: str, index: int) -> int:
    return text[:index].count("\n") + 1


def check_text(text: str, rel: str = "") -> list[TextFinding]:
    """检查一段文本，返回问题列表。"""
    if not text.strip():
        return []
    findings: list[TextFinding] = []
    seen: dict[str, list[int]] = {}

    for match in SENTENCE_RE.finditer(text):
        raw = match.group(0).strip()
        if len(raw) < MIN_SENTENCE_CHARS:
            continue
        key = _normalize(raw)
        if len(key) < MIN_SENTENCE_CHARS:
            continue
        seen.setdefault(key, []).append(match.start())

    for key, positions in seen.items():
        if len(positions) < DUP_THRESHOLD:
            continue
        line = _line_of(text, positions[1])
        snippet = key[:40] + ("…" if len(key) > 40 else "")
        findings.append(TextFinding(
            rel or "<text>", line, "TX001",
            f"同一句话重复 {len(positions)} 次：{snippet} —— 删掉重复，"
            f"或改成真正新增的信息",
        ))

    length = max(1, len(text))
    filler_hits = sum(text.count(p) for p in FILLER_PHRASES)
    density = filler_hits * 1000 / length
    if density > FILLER_PER_1000:
        findings.append(TextFinding(
            rel or "<text>", 1, "TX002",
            f"套话密度偏高（{filler_hits} 处 / {length} 字，约 "
            f"{density:.1f}/千字）—— 删掉空泛的过渡句，直接给信息",
        ))
    return findings


def check_dir(root: Path) -> list[TextFinding]:
    """递归检查目录下的文字文件。"""
    root = Path(root)
    findings: list[TextFinding] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            rel_parts = path.relative_to(root).parts
        except ValueError:
            continue
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        findings += check_text(text, str(path.relative_to(root)))
    return findings


def report(findings: list[TextFinding]) -> str:
    """格式化输出，与 ailint.report 保持同样的形状。"""
    if not findings:
        return "文字检查: 未发现问题"
    lines = [f"文字检查: 发现 {len(findings)} 处", ""]
    lines += [f"  {item}" for item in findings]
    return "\n".join(lines)
