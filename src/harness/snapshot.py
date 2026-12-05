"""续跑快照：客观记录 + 带依据的引导（v1.3 R3）。

设计边界：
- 客观区只写“发生了什么”（可验证）：段序列、最后 thinking、已读路径 + 指纹、
  写入、最后验收、累计 token。
- 引导区只写“接下来别重复什么、从哪继续”，每条都从客观区机械推导，
  不调模型总结，也不替模型下技术结论。
- 快照只追加到续跑轮**末尾 user 消息**，不塞 system、不插中途 system。
- B 方案：续跑时重新取工作区指纹，只作废发生变化 / 已删除文件对应的引导。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ..core.rhythm import content_hash

SNAPSHOT_DIR = Path(".harness") / "snapshots"


def _snapshot_path(root: Path, task_id: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_"
                   for ch in task_id) or "task"
    return Path(root) / SNAPSHOT_DIR / f"{safe}.json"


def save(root: Path, task_id: str, payload: dict[str, Any]) -> Path:
    """落盘快照；失败只忽略（快照不该反过来把任务搞挂）。"""
    path = _snapshot_path(root, task_id)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(payload, saved_at=time.strftime("%Y-%m-%d %H:%M:%S"))
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        temp.replace(path)
    except OSError:
        pass
    return path


def load(root: Path, task_id: str) -> dict[str, Any] | None:
    try:
        raw = json.loads(_snapshot_path(root, task_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def build(task, reason: str, rhythm, reads: dict[str, dict],
          writes: list[str], thinking: str, verify: str,
          spent_tokens: int, proof: dict | None = None) -> dict[str, Any]:
    """从一轮的客观数据生成快照（不调模型）。"""
    segments = rhythm.sequence() if rhythm is not None else "（无）"
    points = []
    acceptance = getattr(task, "acceptance", None) or {}
    for point in (acceptance.get("assert_points") or [])[:5]:
        text = str(point).strip()
        if text and "请在开工前人工补充" not in text:
            points.append(text)
    return {
        "task_id": task.id,
        "title": task.title,
        "reason": reason,
        "segments": segments,
        "longest_same": rhythm.longest_same_run() if rhythm is not None else 0,
        "last_thinking": (thinking or "").strip()[:500],
        "reads": reads,
        "writes": writes[-20:],
        "last_verify": (verify or "").strip()[:500],
        # 一步自证：软止损后模型交出的 target_file / change / evidence。
        # 放客观区（可验证），不放引导区（那是系统建议）。
        "self_proof": dict(proof or {}),
        # 未完成断言点：续跑提示要能说清"还差哪几条没验"
        "assert_points": points,
        "spent_tokens": int(spent_tokens),
        "resume_count": int(getattr(task, "resume_count", 0)),
    }


def _resolve(workspace: Path, rel: str) -> Path:
    target = Path(rel)
    return target if target.is_absolute() else Path(workspace) / rel


def prepare_for_resume(root: Path, task, workspace: Path) -> str:
    """读取快照并渲染成“客观 + 引导”的 user 消息。

    B 方案在这里落地：逐条比对文件指纹，变化/删除的路径只作废相关引导，
    客观记录仍保留（它是上轮事实，不因本轮变化而消失）。
    """
    data = load(root, task.id)
    if not data:
        return ""

    reads: dict[str, dict] = data.get("reads") or {}
    statuses: dict[str, str] = {}
    unchanged: list[str] = []
    invalid: list[str] = []
    for rel, meta in reads.items():
        target = _resolve(workspace, rel)
        if not target.is_file():
            statuses[rel] = "已不存在"
            invalid.append(rel)
        elif meta.get("sha") and content_hash(target) != meta["sha"]:
            statuses[rel] = "已变化"
            invalid.append(rel)
        else:
            statuses[rel] = "未变"
            unchanged.append(rel)

    lines = [
        f"=== 续跑快照 · {task.id} · 触发源 {data.get('reason', 'unknown')} ===",
        "[客观]",
        f"  段序列      {data.get('segments', '（无）')}",
        f"  连续同类    最长 {data.get('longest_same', 0)} 组",
    ]
    thinking = str(data.get("last_thinking", "")).strip()
    if thinking:
        lines.append("  最后 thinking")
        lines.append("    " + thinking.replace("\n", "\n    "))
    if reads:
        lines.append("  已读路径")
        for rel, meta in reads.items():
            mark = statuses.get(rel, "未变")
            lines.append(f"    {rel}（{meta.get('chars', '?')} 字符 / {mark}）")
    writes = data.get("writes") or []
    if writes:
        lines.append("  本轮写入    " + "、".join(writes))
    verify = str(data.get("last_verify", "")).strip()
    if verify:
        lines.append("  最后验收")
        lines.append("    " + verify.replace("\n", "\n    ")[:300])
    points = data.get("assert_points") or []
    if points:
        lines.append("  未完成断言  " + "；".join(points[:3]))
    proof = data.get("self_proof") or {}
    if proof:
        if proof.get("failed"):
            lines.append(f"  自证       未通过（{proof.get('reason', '')}）")
        else:
            lines.append(f"  自证       {proof.get('target_file', '')} · "
                         f"{proof.get('change', '')}")
            lines.append(f"             依据 {proof.get('evidence', '')}")
    lines.append(f"  累计        {data.get('spent_tokens', 0)} token · "
                 f"已续跑 {data.get('resume_count', 0)} 次")

    guidance: list[str] = []
    if unchanged:
        guidance.append(
            "上述文件上轮已读且指纹未变，无需重读（依据：已读路径清单）："
            + "、".join(unchanged[:12]))
    if invalid:
        guidance.append("以下文件已变化 / 已删除，相关“无需重读”建议作废："
                        + "、".join(invalid[:12]))
    if thinking:
        guidance.append("从「最后 thinking」描述的位置继续（依据：最后 thinking）")
    if data.get("longest_same", 0) >= 2:
        guidance.append("上轮同类动作连续占比较高，本轮优先换挡到写入 / 验证"
                        "（依据：段序列）")
    if guidance:
        lines.append("[引导 · 系统建议，可推翻]")
        lines.extend(f"  · {item}" for item in guidance)

    return "\n".join(lines) + "\n"
