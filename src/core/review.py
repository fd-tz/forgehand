"""Reviewer 独立验收：看 diff，不看全文。

解决的是设计文档 A3：
    原文 `diff[:8000]` 截断后仍允许模型输出 LGTM —— 最后一道质量关
    在最需要它的时候静默失效。diff 越大越可能漏审，而恰恰是这种时候
    模型最容易给出 LGTM（它只看得到前半截，前半截可能真没问题）。

修法两条腿：
    1. 超长 diff 按文件分片，逐片审查后再聚合，而不是一刀截断；
    2. 输出必须带 coverage 字段；只要有一片没审到，coverage 就是
       partial，**partial 一律不允许 LGTM** —— 没看完就不能说没问题。

为什么看得是 diff 而不是全文：
    全文会把"本来就有的代码"也算进审查范围，模型容易在无关处挑刺，
    真正的新增改动反而被淹没。diff 才是这次改了什么。
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# 单审查片的字符上限。超过就分片，不截断。
MAX_CHUNK_CHARS = 8000
# 一次最多审几片。超出的片会被标记未审，从而把 coverage 压成 partial。
MAX_CHUNKS = 12


@dataclass
class ReviewFinding:
    """一条审查意见。"""
    file: str
    line: str = ""
    severity: str = "minor"       # blocker / major / minor
    comment: str = ""

    def to_dict(self) -> dict:
        return {"file": self.file, "line": self.line,
                "severity": self.severity, "comment": self.comment}


@dataclass
class ReviewResult:
    """一次审查的结论。"""
    verdict: str = "changes_requested"   # approved / changes_requested
    coverage: str = "full"               # full / partial / none
    findings: list[ReviewFinding] = field(default_factory=list)
    summary: str = ""
    chunks_total: int = 0
    chunks_reviewed: int = 0
    raw_error: str = ""

    @property
    def approved(self) -> bool:
        """能否放行。

        这是 A3 的落地点：**没审全就不能批**。partial / none 一律不放行，
        宁可要人工介入，也不要一个"看起来通过了"的假放行。
        """
        if self.coverage != "full":
            return False
        if self.verdict != "approved":
            return False
        return not any(f.severity == "blocker" for f in self.findings)

    @property
    def blockers(self) -> list[ReviewFinding]:
        return [f for f in self.findings if f.severity == "blocker"]

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict, "coverage": self.coverage,
            "summary": self.summary, "chunks_total": self.chunks_total,
            "chunks_reviewed": self.chunks_reviewed,
            "findings": [f.to_dict() for f in self.findings],
            "approved": self.approved,
        }

    def report(self) -> str:
        """给人看的审查报告。"""
        flag = "通过" if self.approved else "未通过"
        lines = [f"[{flag}] coverage={self.coverage} "
                 f"（审查 {self.chunks_reviewed}/{self.chunks_total} 片）"]
        if self.summary:
            lines.append(f"  结论: {self.summary}")
        if self.coverage != "full":
            lines.append("  注意: 未完整审查，按规则不得放行，需人工确认")
        for finding in self.findings:
            loc = f"{finding.file}:{finding.line}" if finding.line else finding.file
            lines.append(f"  [{finding.severity}] {loc} — {finding.comment}")
        if self.raw_error:
            lines.append(f"  解析异常: {self.raw_error}")
        return "\n".join(lines)


# ---------------- 取 diff ----------------

def collect_diff(workspace: Path, root: Path | None = None) -> str:
    """取本次改动。git 可用就用 git diff，不可用则退化为列出文件内容。

    退化路径必须存在：工作区常常不是 git 仓库（尤其 Windows 上用户直接
    解压就跑）。这时如果返回空，Reviewer 就会审一个空 diff 并给出 LGTM ——
    比报错更危险。退化成"列出文件+内容"，至少让它看到真实的东西。
    """
    workspace = Path(workspace).resolve()
    for base in ([root, workspace] if root else [workspace]):
        if base is None:
            continue
        try:
            proc = subprocess.run(
                ["git", "diff", "--no-color", "--", "."], cwd=str(base),
                capture_output=True, text=True, timeout=30)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
            # 没 commit 过的仓库：先看有没有未跟踪文件
            proc = subprocess.run(
                ["git", "status", "--porcelain"], cwd=str(base),
                capture_output=True, text=True, timeout=30)
            if proc.returncode == 0 and proc.stdout.strip():
                return _diff_from_untracked(base)
        except (OSError, subprocess.SubprocessError):
            continue
    return _fallback_listing(workspace)


def _diff_from_untracked(base: Path) -> str:
    """把未跟踪文件拼成 diff 形态。"""
    proc = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"],
                          cwd=str(base), capture_output=True, text=True, timeout=30)
    parts: list[str] = []
    for rel in (proc.stdout or "").splitlines():
        rel = rel.strip()
        if not rel:
            continue
        target = Path(base) / rel
        if not target.is_file():
            continue
        try:
            body = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        parts.append(f"--- /dev/null\n+++ b/{rel}\n"
                     + "\n".join(f"+{line}" for line in body.splitlines()[:400]))
    return "\n".join(parts)


SKIP_DIRS = {".git", ".agent_cache", "__pycache__", "node_modules", ".worktrees",
             ".harness", ".venv", "venv"}


def _fallback_listing(workspace: Path) -> str:
    """非 git 环境：列出源码文件内容，作为"改动"的近似。"""
    parts: list[str] = []
    for path in sorted(workspace.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(workspace).parts):
            continue
        if path.suffix not in (".py", ".js", ".ts", ".html", ".css", ".md"):
            continue
        try:
            body = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = path.relative_to(workspace).as_posix()
        parts.append(f"--- a/{rel}\n+++ b/{rel}\n"
                     + "\n".join(f"+{line}" for line in body.splitlines()[:400]))
    return "\n".join(parts)


# ---------------- 分片 ----------------

def split_diff(diff: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """按文件边界分片，绝不从半个 diff 中间切断。

    为什么按 `diff --git` / `--- ` 这种文件头切，而不是按字符数硬切：
    硬切会把一个文件的改动劈成两半，两片各自看起来都不完整，
    模型反而更容易误判。按文件切，每片都是完整的一个或几个文件。
    """
    if not diff.strip():
        return []
    marker = re.compile(r"^(diff --git |--- )", re.MULTILINE)
    positions = [m.start() for m in marker.finditer(diff)]
    if not positions or positions[0] != 0:
        positions.insert(0, 0)

    chunks: list[str] = []
    buffer = ""
    for index, start in enumerate(positions):
        end = positions[index + 1] if index + 1 < len(positions) else len(diff)
        piece = diff[start:end]
        if len(buffer) + len(piece) > max_chars and buffer:
            chunks.append(buffer)
            buffer = piece
        else:
            buffer += piece
    if buffer.strip():
        chunks.append(buffer)
    return chunks


# ---------------- 解析模型输出 ----------------

def parse_review(text: str, chunks_total: int = 0,
                 chunks_reviewed: int = 0) -> ReviewResult:
    """解析 Reviewer 给出的结构化审查结论。

    模型可能返回纯 JSON、带代码围栏的 JSON，或夹在一段话里的 JSON。
    三种都要能提取。提取不到就返回 coverage=none —— 拿不到结论时
    默认是"没审过"，绝不默认是"通过"。
    """
    result = ReviewResult(chunks_total=chunks_total,
                          chunks_reviewed=chunks_reviewed)
    if not text or not text.strip():
        result.coverage = "none"
        result.summary = "Reviewer 没有给出任何输出"
        return result

    data = _extract_json(text)
    if data is None:
        result.coverage = "none"
        result.raw_error = "无法解析审查结论（应为 JSON）"
        result.summary = text.strip()[:200]
        return result

    verdict = str(data.get("verdict", "")).strip().lower()
    # LGTM / approve 都算批准，但只在 coverage 为 full 时才生效
    if verdict in ("approved", "approve", "lgtm", "pass", "通过"):
        result.verdict = "approved"
    else:
        result.verdict = "changes_requested"

    coverage = str(data.get("coverage", "")).strip().lower()
    if coverage in ("full", "partial", "none"):
        result.coverage = coverage
    else:
        # 没声明 coverage 就按实际审查片数算：这是防"只审了一片却说全审了"
        if chunks_total and chunks_reviewed < chunks_total:
            result.coverage = "partial"
        else:
            result.coverage = "full" if chunks_reviewed else "none"

    result.summary = str(data.get("summary", ""))[:400]
    result.findings = parse_findings(data.get("findings"))
    return result


def parse_findings(raw: object) -> list[ReviewFinding]:
    """解析 findings 数组；坏数据跳过而不是让整次解析失败。

    独立出来是因为它是纯数据转换，单独放更好测 ——
    而且 findings 是最容易被模型填错的部分（写成字符串、漏字段等）。
    """
    findings: list[ReviewFinding] = []
    if not isinstance(raw, list):
        return findings
    for item in raw:
        if not isinstance(item, dict):
            continue
        severity = str(item.get("severity", "minor")).strip().lower()
        if severity not in ("blocker", "major", "minor"):
            severity = "minor"
        findings.append(ReviewFinding(
            file=str(item.get("file", ""))[:120],
            line=str(item.get("line", ""))[:20],
            severity=severity,
            comment=str(item.get("comment", ""))[:300],
        ))
    return findings


def _extract_json(text: str) -> dict | None:
    """从可能带围栏或夹叙夹议的文本里取出 JSON 对象。"""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\n?", "", stripped)
        stripped = re.sub(r"```$", "", stripped).strip()
    try:
        data = json.loads(stripped)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{[^{}]*\{?[^{}]*\}?[^{}]*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


# ---------------- 聚合 ----------------

def aggregate(results: list[ReviewResult]) -> ReviewResult:
    """把多片审查结果聚成一份。

    聚合规则刻意保守：任一片 partial，整体就是 partial；
    任一片有 blocker，整体就不通过。取最差的那个，不取平均 ——
    质量关的语义是"全都好才算好"。
    """
    if not results:
        return ReviewResult(coverage="none", summary="没有可聚合的审查结果")

    merged = ReviewResult(
        chunks_total=sum(r.chunks_total for r in results),
        chunks_reviewed=sum(r.chunks_reviewed for r in results),
    )
    merged.findings = [f for r in results for f in r.findings]

    if any(r.coverage == "none" for r in results):
        merged.coverage = "none"
    elif any(r.coverage == "partial" for r in results):
        merged.coverage = "partial"
    else:
        merged.coverage = "full"

    merged.verdict = ("approved"
                      if all(r.verdict == "approved" for r in results)
                      else "changes_requested")
    merged.summary = "；".join(r.summary for r in results if r.summary)[:400]
    merged.raw_error = "；".join(r.raw_error for r in results if r.raw_error)[:300]
    return merged
