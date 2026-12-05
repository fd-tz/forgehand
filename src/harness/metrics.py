"""自主完成率：先能量化，再谈优化。

口径写死，避免以后各说各话：
- 分母 = 所有 `done` 任务；
- 分子 = `done` 且 `resume_count == 0` 的任务（没有人工续跑）；
- 自动修复轮不算人工介入（它走 `retry_count`，不改 `resume_count`）。
"""
from __future__ import annotations


def summary(tasks) -> dict:
    tasks = list(tasks)
    done = [t for t in tasks if t.status == "done"]
    clean = [t for t in done if int(getattr(t, "resume_count", 0) or 0) == 0]
    blocked = [t for t in tasks if t.status == "blocked"]
    hard = [t for t in tasks if t.status == "failed_hard"]
    rate = (len(clean) / len(done)) if done else 0.0
    return {
        "total": len(tasks),
        "done": len(done),
        "done_clean": len(clean),
        "rate": round(rate, 3),
        "blocked": len(blocked),
        "failed_hard": len(hard),
        "resumes": sum(int(getattr(t, "resume_count", 0) or 0) for t in tasks),
        "retries": sum(int(getattr(t, "retry_count", 0) or 0) for t in tasks),
        "hints": sum(int(getattr(t, "hint_count", 0) or 0) for t in tasks),
    }


def line(stats: dict) -> str:
    """给 CLI / 状态栏用的一行摘要。"""
    percent = round(stats.get("rate", 0.0) * 100)
    return (f"自主完成 {stats.get('done_clean', 0)}/{stats.get('done', 0)}"
            f"（{percent}%） · 阻塞 {stats.get('blocked', 0)}"
            f" · 熔断 {stats.get('failed_hard', 0)}"
            f" · 续跑 {stats.get('resumes', 0)} 次"
            f" · 补意图 {stats.get('hints', 0)} 次")
