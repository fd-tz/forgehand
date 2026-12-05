"""LLM-as-a-Judge：用模型读任务要求 + 产出文档，给一个可解释的分数。

为什么需要它：
    代码场景有 pytest / ruff 这种确定性验收；写作与调研没有。
    只检查"文件存在"等于没验收，而人工逐篇读又不可持续。
    所以加一个独立评审调用：给要求、给文档、给评分标准，让它输出
    JSON（score / verdict / issues），再由代码做阈值判定。

三条边界：
    1. **只评文档**，不评代码；代码仍走 pytest + ruff + ai-lint。
    2. **一次调用**，不循环、不让评委自己改文件；费用可控。
    3. 解析失败/调用失败一律判**不通过** —— 没评分依据时不能默认放行。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import llm

TEXT_SUFFIXES = {".md", ".txt", ".rst"}
SKIP_DIRS = {".git", ".agent_cache", ".worktrees", "__pycache__",
             "node_modules", ".venv", "venv", ".harness"}

DEFAULT_MIN_SCORE = 0.7
DEFAULT_MAX_CHARS = 12000


@dataclass
class JudgeResult:
    """一次评审的结论。usage 字段由调用方记账，不在这里扣预算。"""
    ok: bool
    score: float = 0.0
    verdict: str = "fail"
    summary: str = ""
    issues: list[str] = field(default_factory=list)
    error: str = ""
    raw_text: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    total_tokens: int = 0

    def report(self, min_score: float = DEFAULT_MIN_SCORE) -> str:
        if self.error:
            lines = [f"[JUDGE 未通过] {self.error}"]
            if self.raw_text:
                lines.append(f"  原始输出: {self.raw_text[:160]}")
            return "\n".join(lines)
        mark = "通过" if self.ok else "未通过"
        lines = [f"[JUDGE {mark}] score={self.score:.2f}（阈值 {min_score:.2f}）"]
        if self.summary:
            lines.append(f"  结论: {self.summary}")
        for issue in self.issues[:10]:
            lines.append(f"  - {issue}")
        return "\n".join(lines)


def collect_documents(workspace: Path, max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """收集工作区里的文字产出，拼成给评委看的材料。

    只收 .md/.txt/.rst，跳过缓存与运行目录。总量封顶：
    评委看 100 万字和看 1.2 万字，结论不会差多少，但费用差两个数量级。
    """
    workspace = Path(workspace)
    parts: list[str] = []
    used = 0
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            rel_parts = path.relative_to(workspace).parts
        except ValueError:
            continue
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not text:
            continue
        rel = path.relative_to(workspace).as_posix()
        block = f"## {rel}\n{text}\n"
        if used + len(block) > max_chars:
            remain = max_chars - used
            if remain <= 0:
                break
            block = block[:remain] + "\n…（材料超长，已截断）\n"
        parts.append(block)
        used += len(block)
        if used >= max_chars:
            break
    return "\n".join(parts)


def build_prompt(task_title: str, assert_points: list[str],
                 documents: str) -> str:
    """拼评审 prompt。要求越具体，评分越稳定。"""
    points = "\n".join(f"- {p}" for p in assert_points) or "- 内容需覆盖任务要求"
    return (
        "你是独立的验收评审。只根据任务要求与给出的文档打分，不臆测、不参考文档之外的内容。\n\n"
        f"# 任务\n{task_title}\n\n"
        f"# 验收要点\n{points}\n\n"
        "# 文档\n"
        f"{documents}\n\n"
        "# 输出要求\n"
        "只输出一个 JSON 对象，不要代码围栏、不要解释：\n"
        '{"score": 0.0 到 1.0 之间的数字, '
        '"verdict": "pass" 或 "fail", '
        '"summary": "一句话结论", '
        '"issues": ["具体问题1", "具体问题2"]}\n'
        "评分标准：内容是否覆盖验收要点（0.4）、是否具体可核查而非空泛（0.3）、"
        "结构是否清晰（0.2）、是否有重复/套话（0.1）。"
    )


def _extract_json(text: str) -> dict[str, Any] | None:
    """从可能带围栏/夹叙夹议的输出里取 JSON 对象。"""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\n?", "", stripped)
        stripped = re.sub(r"```$", "", stripped).strip()
    try:
        data = json.loads(stripped)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def parse_judge(text: str, min_score: float = DEFAULT_MIN_SCORE) -> JudgeResult:
    """解析评委输出；拿不到结论时默认不通过，绝不默认放行。"""
    data = _extract_json(text or "")
    if data is None:
        return JudgeResult(ok=False, error="评审输出无法解析为 JSON",
                           summary=(text or "")[:200])

    try:
        score = float(data.get("score", 0.0))
    except (TypeError, ValueError):
        score = 0.0
    # 兼容 0-100 的写法
    if 1.0 < score <= 100.0:
        score /= 100.0
    score = max(0.0, min(1.0, score))

    verdict = str(data.get("verdict", "")).strip().lower()
    issues_raw = data.get("issues") or []
    issues = []
    if isinstance(issues_raw, list):
        for item in issues_raw[:20]:
            if isinstance(item, dict):
                issues.append(str(item.get("comment") or item)[:300])
            else:
                issues.append(str(item)[:300])

    approved = score >= min_score and verdict not in ("fail", "failed", "reject")
    return JudgeResult(
        ok=approved, score=score,
        verdict=verdict or ("pass" if approved else "fail"),
        summary=str(data.get("summary", ""))[:400], issues=issues,
    )


def judge_documents(task_title: str, assert_points: list[str], documents: str,
                    api_key: str, model: str, base_url: str,
                    timeout: int = 120, min_score: float = DEFAULT_MIN_SCORE,
                    max_tokens: int = 3000, max_retries: int = 1) -> JudgeResult:
    """调用模型做一次评审。调用失败时返回 ok=False，不抛给主流程。"""
    if not documents.strip():
        return JudgeResult(ok=False, error="工作区没有可评分的文档（.md/.txt/.rst）")
    prompt = build_prompt(task_title, assert_points, documents)
    try:
        result = llm.chat(
            messages=[{"role": "user", "content": prompt}],
            api_key=api_key, model=model, base_url=base_url,
            timeout=timeout, max_tokens=max_tokens,
            max_retries=max_retries,
        )
    except llm.LLMError as exc:
        return JudgeResult(ok=False, error=f"评审调用失败: {exc}")

    judged = parse_judge(result.content, min_score=min_score)
    judged.raw_text = (result.content or "")[:500]
    judged.prompt_tokens = result.prompt_tokens
    judged.completion_tokens = result.completion_tokens
    judged.cached_tokens = getattr(result, "cached_tokens", 0) or 0
    judged.total_tokens = result.total_tokens
    return judged
