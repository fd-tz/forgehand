"""续跑的准备工作：复验收尾 + 新预算 + 快照/病历单。

从 loop.py 拆出来：`resume()` 本身只该负责"选任务、校验可续、调 _execute_task"，
而这些准备逻辑既长又独立，放在 loop 里会把文件顶过 800 行守卫。
"""
from __future__ import annotations

from .results import RoundResult

RESUMABLE_ABORTS = ("budget_exceeded", "max_rounds", "step_limit",
                    "group_limit", "stalled", "loop_detected")


def try_finish_from_verify(loop, match) -> RoundResult | None:
    """上次可能已收尾，只是收尾前撞了预算/步数：先复验，通过就直接 done。

    不这么做的话，续跑会把同一份活从头再跑一遍 —— 又慢又烧钱，
    看起来就像"已经完成的任务还在硬止损"。
    """
    if not str(match.last_abort).startswith(RESUMABLE_ABORTS):
        return None
    if not ((match.acceptance or {}).get("commands") or []):
        return None
    try:
        passed, _output = loop._verify(match, loop.workspace_for(match))
    except Exception:      # noqa: BLE001 —— 复验失败就当没过
        passed = False
    if not passed:
        return None
    loop.tasks.change_status(match.id, "in_progress",
                             note="续跑前复验：验收命令全部通过，直接收尾")
    loop.tasks.change_status(match.id, "done",
                             note="续跑前复验通过：上次已收尾，未再调用模型")
    match.last_abort = ""
    loop.tasks.save()
    return RoundResult(match.id, True, "续跑前复验通过，任务已收尾", 0, 0)


def prepare(loop, match) -> None:
    """续跑上下文：新预算 + 上次进度 + 病历单。"""
    match.resume_count += 1
    loop.pending_resume_note = (
        f"这是第 {match.resume_count} 次续跑。上一次因为「{match.last_abort}」停下，"
        f"累计已消耗 {match.spent_tokens} token。\n"
        f"不要从头重写，也不要在开头把全部文件重读一遍；"
        f"先看末尾快照，只补真正需要的信息。"
    )
    from .snapshot import prepare_for_resume

    loop.pending_resume_snapshot = prepare_for_resume(
        loop.root, match, loop.workspace_for(match))
    # 续跑必须**新开一段任务预算**：否则同一任务 ID 的 guard 还停在
    # 上一轮已耗尽的状态，一进 _execute_task 立刻又 budget_exceeded，
    # 用户每点一次续跑都只看到同一条硬止损 —— 就是"一直续跑"的死循环。
    loop.guard.reset_task()
    loop._budget_task_id = match.id
    # 进程重启后续跑：病历单从落盘文件读回，别让上一轮的具体报错丢掉。
    from . import bug_report as bugmod

    loop.pending_bug_report = bugmod.load(loop.root, match.id)
    loop.tasks.save()
    loop.tasks.change_status(match.id, "in_progress")
