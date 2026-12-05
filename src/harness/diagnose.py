"""任务停止原因与下一步动作（UI 的“停止原因”卡片）。

原则：不要把“为什么停”只写成一句 llm_error。用户需要知道：
1. 为什么停（预算 / 验收 / 网络 / Hook / 卡死）；
2. 现在该怎么做；
3. 是“直接续跑”，还是“先改代码 / 改配置，再回炉”。

这个模块是纯函数，UI 和 CLI 都能用；不调用模型。
"""
from __future__ import annotations

from .tasks import RESUMABLE_REASONS, Task


SUGGESTIONS: dict[str, list[str]] = {
    "budget_exceeded": ["提高 budget.per_task_tokens", "把任务拆小", "换更便宜的模型"],
    "session_budget_exceeded": ["先看已完成成果", "拆小任务", "提高 max_session_tokens"],
    "max_rounds_exhausted": ["提高 budget.max_rounds", "把任务拆细", "换更强模型"],
    "step_limit": ["把任务拆细", "提高 MAX_TOOL_STEPS", "先规划再连续执行"],
    "group_limit": ["把任务拆细", "减少重复读 / 验证", "直接回炉重造"],
    "loop_detected": ["检查是否反复读同一文件", "换更强模型", "把任务拆小"],
    "hook_failed": ["检查 .harness/hooks 脚本", "修好 Hook 后再续跑"],
    "llm_error": ["检查网络与 API Key", "确认余额", "稍后重试"],
    "repeated_error": ["人工修这个错", "改写任务描述", "换模型"],
    "verify_failed": ["先看验收输出并修代码", "补验收断言", "回炉重造"],
    "stopped": ["补充条件或人工指令", "确认不要重跑旧方向", "再续跑"],
    "stalled": ["补人工指令，改变策略", "检查是否反复读同一文件", "拆小任务"],
}

ACTIONS: dict[str, str] = {
    "budget_exceeded": "硬止损：直接点续跑即可，续跑会开新额度。",
    "session_budget_exceeded": "硬止损：直接点续跑即可；如果总账已封顶，先新开会话。",
    "max_rounds_exhausted": "硬止损：直接点续跑即可，会进入新一轮。",
    "step_limit": "硬止损：直接点续跑即可。",
    "group_limit": "硬止损：直接点续跑即可；如果验收失败再回炉重造。",
    "loop_detected": "硬止损：直接点续跑即可；建议顺手补一句人工指令避免再次空转。",
    "hook_failed": "先修好 pre_task Hook，再点续跑；不要为了通过而禁用 Hook。",
    "llm_error": "先确认网络 / Key / 余额，再点续跑；不需要改任务。",
    "repeated_error": "先人工修掉重复错误，或补人工指令后回炉。",
    "verify_failed": "不能只续跑：先看验收输出修代码，或点回炉重造并填写重做建议。",
    "stopped": "这是人工强制停止；先补条件/指令，再点续跑。",
    "stalled": "没有有效写入：先补人工指令或换策略，再续跑。",
}


def diagnose(task: Task) -> dict:
    """返回 UI 可直接展示的诊断结果。"""
    if task.status == "done":
        return {"reason": "", "status": task.status, "can_resume": False,
                "action": "任务已完成，无需续跑。", "suggestions": [],
                "detail": task.note[:800], "last_error": task.last_error}
    if task.status == "in_progress":
        return {"reason": "in_progress", "status": task.status,
                "can_resume": True,
                "action": "点“续跑”会先把中断任务退回 pending，再重新运行。",
                "suggestions": [], "detail": task.note[:800],
                "last_error": task.last_error}

    reason = task.last_abort or ("verify_failed" if task.status == "blocked" else "")
    if task.status == "blocked" and not task.last_abort:
        reason = ("group_limit" if "12 组" in task.note else
                  next((r for r in RESUMABLE_REASONS if r in task.note), reason))
    resumable = bool(task.status == "blocked"
                     and any(task.last_abort.startswith(r) for r in RESUMABLE_REASONS))
    if reason in RESUMABLE_REASONS:
        resumable = True
    if not reason:
        reason = "unknown"
    tips = list(SUGGESTIONS.get(reason, []))
    action = ACTIONS.get(reason, "先看下方详情；修好问题后再回炉或续跑。")
    if reason == "verify_failed":
        resumable = False
        action = ACTIONS["verify_failed"]
    if not resumable:
        action += " 不要直接点续跑；修好后用“回炉重造”。"
    return {
        "reason": reason,
        "status": task.status,
        "can_resume": bool(resumable),
        "action": action,
        "suggestions": tips,
        "detail": (task.note or "")[:800],
        "last_error": task.last_error[:500],
    }
