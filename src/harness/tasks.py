"""tasks.json 读写与状态机。

铁律：任务只能改状态，不能删除、不能原地改写描述 —— 防止 Agent 把难题"改没"。
确需修订时新建带 revision 的任务并把原任务标为 superseded，且必须人工确认。
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

VALID_STATUS = ("pending", "in_progress", "done", "blocked", "superseded",
                "failed_hard")
# done 是终态：验收通过的任务不允许再被作废，否则"完成"这个结论可以被事后抹掉。
# failed_hard 也是终态：回炉链熔断后不允许再自动重开（CHG-12）——
# 44 轮 / 497 万 token 的那条链，缺的就是这个"到点就停"。
TRANSITIONS: dict[str, set[str]] = {
    "pending": {"in_progress", "blocked", "superseded", "failed_hard"},
    "in_progress": {"done", "blocked", "pending", "superseded", "failed_hard"},
    "blocked": {"in_progress", "superseded", "failed_hard"},
    "done": set(),
    "superseded": set(),
    "failed_hard": set(),
}
TERMINAL_STATUS = ("done", "superseded", "failed_hard")


class TaskError(RuntimeError):
    """任务状态机拒绝操作。"""


def clean_rework_title(title: str) -> str:
    """去掉层层叠加的「回炉: / 回炉修复:」前缀，留下原任务名。"""
    text = str(title or "").strip()
    prefixes = ("回炉修复:", "回炉复验:", "回炉:", "回炉：")
    changed = True
    while changed:
        changed = False
        for prefix in prefixes:
            if text.startswith(prefix):
                text = text[len(prefix):].strip()
                changed = True
                break
    return text


@dataclass
class Task:
    """一个原子任务。没有 acceptance 的任务不允许进入 in_progress。"""
    id: str
    title: str
    instruction: str = ""
    status: str = "pending"
    acceptance: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    revision: int = 1
    supersedes: str | None = None
    note: str = ""
    # 人工补充建议：回炉重造时用户写的那句话，直接注入下一轮 Prompt。
    human_hint: str = ""
    # CHG-27：人补意图次数。目标是把「人补了几次」量出来，0 才算完整生成。
    hint_count: int = 0
    # parent：由 Planner 拆出来的子任务指向父任务 ID，父任务为 None。
    # 有它才能回答"这个大任务的子任务都做完了吗"，否则父任务永远无法收尾。
    parent: str | None = None
    # assignee：本任务由哪个角色执行。缺省 single（P0 单 Agent 全能模式）。
    # P1 起由它决定写权限 —— Coder 不能写 tests/，Tester 不能写 src/。
    # 必须从任务读，而不是全局配置：同一个项目里不同任务的角色本就不同。
    assignee: str = "single"
    # profile：本任务属于哪个场景（code / research / writing）。
    # 空串表示沿用全局配置。必须按任务存：同一个项目里可以既有代码任务
    # 又有写作任务，全局 profile 会让它们互相串味。
    profile: str = ""
    # 续跑：撞到上限不等于做不出来，允许人工再发起一轮。
    # resume_count 记第几次续跑，last_abort 记上次为什么停 —— 续跑时要把原因
    # 告诉模型，否则它会重头再来一遍。
    resume_count: int = 0
    last_abort: str = ""
    # last_error：最近一次**技术性**失败（网络 / API），与 last_abort 分开。
    # 为什么要分开：last_abort 回答"任务为什么停"，决定能不能续跑；
    # 而一次网络抖动不该把"预算用尽"这个结论冲掉 ——
    # 冲掉之后任务就再也找不回来了（真实发生过）。
    last_error: str = ""
    spent_tokens: int = 0      # 跨续跑累计消耗，用于显示总花费
    # retry_count：回炉链计数（CHG-12）。按【父任务 / 链 ID】累计且跨子任务共享，
    # 每次回炉 +1；到 3 次标 failed_hard 并告警，绝不再自动重开。
    # 必须落在任务上而不是循环内存里 —— 断点续跑 / 进程重启都不该把它清零。
    retry_count: int = 0
    llm_retry_count: int = 0

    def __post_init__(self) -> None:
        if not str(self.instruction or "").strip():
            self.instruction = self.title

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title,
            "instruction": self.instruction, "status": self.status,
            "acceptance": self.acceptance, "depends_on": self.depends_on,
            "revision": self.revision, "supersedes": self.supersedes,
            "note": self.note, "human_hint": self.human_hint,
            "hint_count": int(getattr(self, "hint_count", 0) or 0),
            "resume_count": self.resume_count, "last_abort": self.last_abort,
            "last_error": self.last_error,
            "spent_tokens": self.spent_tokens, "assignee": self.assignee,
            "parent": self.parent, "profile": self.profile,
            "retry_count": self.retry_count,
            "llm_retry_count": self.llm_retry_count,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        return cls(
            id=data["id"], title=data["title"],
            instruction=data.get("instruction", data["title"]),
            status=data.get("status", "pending"),
            acceptance=data.get("acceptance", {}), depends_on=data.get("depends_on", []),
            revision=int(data.get("revision", 1)), supersedes=data.get("supersedes"),
            note=data.get("note", ""),
            human_hint=data.get("human_hint", ""),
        hint_count=int(data.get("hint_count", 0) or 0),
            resume_count=int(data.get("resume_count", 0)),
            last_abort=data.get("last_abort", ""),
            last_error=data.get("last_error", ""),
            spent_tokens=int(data.get("spent_tokens", 0)),
            assignee=data.get("assignee") or "single",
            parent=data.get("parent"),
            profile=data.get("profile") or "",
            retry_count=int(data.get("retry_count", 0) or 0),
        )

    @property
    def can_resume(self) -> bool:
        """被阻塞、且是因上限或环境问题而停的，才允许续跑。

        验收失败（verify_failed）不在此列 —— 那要改的是任务本身或实现，
        再给一轮额度通常只是重复烧钱。

        llm_error 为什么算可续：那是网络 / Key / 服务端的问题，
        不是任务做不出来。真实发生过 —— 任务先因 budget_exceeded 停下（可续），
        续跑时网络抖了一下记成 llm_error，于是它从可续列表里消失了，
        用户再点续跑只看到"没有可续跑的任务"，前面花的钱全白费。
        """
        if self.status != "blocked":
            return False
        # 兼容旧快照：旧版可能没把 last_abort 留下来；从 note 里认出
        # 硬止损原因，仍允许续跑。
        if not self.last_abort:
            if "12 组" in self.note:
                return True
            if any(r in self.note for r in RESUMABLE_REASONS):
                return True
        # 写成集合 + startswith 遍历，别用一串 and/or ——
        # 那种写法靠运算符优先级"碰巧正确"，加一个条件就极易写错。
        return any(self.last_abort.startswith(r) for r in RESUMABLE_REASONS)


# 可续跑的停止原因。集中在这里，避免散落在判断表达式里。
RESUMABLE_REASONS = (
    "budget_exceeded",        # 单任务预算用尽
    "session_budget_exceeded",  # 会话总账用尽
    "max_rounds_exhausted",   # Ralph 轮次用尽
    "step_limit",             # 单轮工具步数用尽
    "loop_detected",          # 连续 3 组全满同类，判定空转（v1.3）
    "group_limit",            # 单轮 12 组动作用尽（v1.3）
    "hook_failed",            # 任务前 Hook 失败（P4）
    "llm_error",              # 网络 / Key / 服务端问题，不是任务本身的问题
    "stopped",                # 用户主动强制停止
    "stalled",                # 有动作但没有有效写入（v1.4）
)


class TaskStore:
    """任务集合的持久化容器。"""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.tasks: list[Task] = []
        self._load()

    def _load(self) -> None:
        """载入；文件不存在则初始化为空集合。"""
        if not self.path.is_file():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.tasks = [Task.from_dict(item) for item in data.get("tasks", [])]

    def save(self) -> None:
        """落盘。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "tasks": [t.to_dict() for t in self.tasks]}
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, task_id: str) -> Task:
        """按 ID 取任务。"""
        for task in self.tasks:
            if task.id == task_id:
                return task
        raise TaskError(f"任务不存在: {task_id}")

    def add(self, task: Task) -> Task:
        """新增任务；ID 重复直接拒绝。"""
        if any(t.id == task.id for t in self.tasks):
            raise TaskError(f"任务 ID 重复: {task.id}")
        self.tasks.append(task)
        self.save()
        return task

    def delete(self, task_id: str) -> None:
        """永远不允许删除 —— 这是防"把难题改没"的核心约束。"""
        raise TaskError("禁止删除任务。如需作废，请标为 superseded（需人工确认）。")

    def recover_in_progress(self, note: str = "恢复中断任务") -> int:
        """把没有进程在跑的 in_progress 任务退回 pending。

        UI 进程被关闭 / 崩溃时，任务会卡在 in_progress，run_next 永远看不到它；
        用户点“续跑”也会因为状态不匹配而没有反应。这里只做状态回退，不删数据。
        """
        count = 0
        for task in list(self.tasks):
            if task.status == "in_progress":
                self.change_status(task.id, "pending", note=note)
                count += 1
        return count

    def archived(self) -> list[Task]:
        """读取归档任务（删除/回炉历史），用于 ID 唯一性与回炉计数。"""
        archive_path = self.path.parent / "tasks_archive.json"
        try:
            data = json.loads(archive_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [Task.from_dict(item) for item in data if isinstance(item, dict)]

    def repair_orphans(self, note: str = "父任务缺失，自动恢复占位，可删除或重新拆分") -> int:
        """给父任务缺失的子任务补一个占位根，避免 UI 把它们当成多个独立根。"""
        created = 0
        known = {t.id for t in self.tasks}
        for task in list(self.tasks):
            parent = task.parent
            if parent and parent not in known:
                self.tasks.append(Task(
                    parent, f"{parent} · 自动恢复的父任务", status="blocked",
                    note=note))
                known.add(parent)
                created += 1
        if created:
            self.save()
        return created

    def known_ids(self) -> set[str]:
        """活动任务 + 归档任务的 ID，防止回炉 ID 被重复使用。"""
        return {t.id for t in self.tasks} | {t.id for t in self.archived()}

    def archive(self, task_ids: list[str]) -> int:
        """删除任务（含子任务）到 .harness/tasks_archive.json。

        这是 UI 的“删除任务”语义：从活动任务列表移除，但保留原始 JSON
        到归档文件，避免真正丢历史。正在运行的任务拒绝删除。
        """
        requested = {str(x) for x in task_ids if x}
        if not requested:
            raise TaskError("没有指定要删除的任务")
        for task_id in requested:
            if self.get(task_id).status == "in_progress":
                raise TaskError(f"任务 {task_id} 正在运行，不能删除")
        changed = True
        while changed:
            changed = False
            for task in self.tasks:
                if task.parent in requested and task.id not in requested:
                    requested.add(task.id)
                    changed = True
        removed = [t for t in self.tasks if t.id in requested]
        if not removed:
            raise TaskError("没有找到要删除的任务")
        archive_path = self.path.parent / "tasks_archive.json"
        try:
            archived = json.loads(archive_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            archived = []
        if not isinstance(archived, list):
            archived = []
        archived.extend(dict(t.to_dict(), archived_at=time.strftime("%Y-%m-%d %H:%M:%S"))
                        for t in removed)
        archive_path.write_text(json.dumps(archived, ensure_ascii=False, indent=2),
                                encoding="utf-8")
        self.tasks = [t for t in self.tasks if t.id not in requested]
        self.save()
        return len(removed)

    def children_of(self, parent_id: str) -> list[Task]:
        """列出某个父任务下的子任务（按创建顺序）。"""
        return [t for t in self.tasks if t.parent == parent_id]

    def unmet_dependencies(self, task: Task) -> list[str]:
        """返回尚未完成的依赖 ID；空列表表示依赖已满足。"""
        done_ids = {t.id for t in self.tasks if t.status == "done"}
        return [d for d in task.depends_on if d not in done_ids]

    def can_start(self, task: Task) -> bool:
        """依赖是否都已满足。未满足的任务被阻塞，不能开工。

        注意"阻塞"不等于"失败"：它只是还没轮到，等依赖 done 后自动可开工。
        所以这里不改状态、也不报错 —— 改状态会把可恢复的等待变成终局。
        """
        return not self.unmet_dependencies(task)

    def add_subtasks(self, parent_id: str, specs: list[dict[str, Any]]) -> list[Task]:
        """在父任务下追加子任务；未指定 depends_on 时自动串到上一个兄弟之后。

        自动串联的意义：P1 不并行，Planner → Coder → Tester → Reviewer 的顺序
        必须被任务图强制，而不是靠"谁先被写进文件"这种脆弱的排列约定。
        """
        created: list[Task] = []
        prev: str | None = None
        try:
            parent_task = self.get(parent_id)
        except TaskError:
            parent_task = None
        inherited_profile = getattr(parent_task, "profile", "") if parent_task else ""
        for index, spec in enumerate(specs, 1):
            task_id = f"{parent_id}-{index}"
            deps = spec.get("depends_on")
            depends = list(deps) if deps else ([prev] if prev else [])
            task = Task(
                id=task_id, title=str(spec["title"]),
                assignee=str(spec.get("assignee") or "single"),
                acceptance=dict(spec.get("acceptance") or {}),
                depends_on=depends, parent=parent_id,
                # 子任务默认继承父任务场景：调研任务拆出来的子任务
                # 不该突然按代码场景去跑 pytest。
                profile=str(spec.get("profile") or inherited_profile),
            )
            self.add(task)
            created.append(task)
            prev = task_id
        return created

    def change_status(self, task_id: str, new_status: str, note: str = "",
                      human_confirmed: bool = False) -> Task:
        """状态迁移。superseded 必须人工确认；in_progress 必须有验收标准。"""
        task = self.get(task_id)
        if new_status not in VALID_STATUS:
            raise TaskError(f"非法状态: {new_status}；合法值: {VALID_STATUS}")
        if new_status not in TRANSITIONS[task.status]:
            raise TaskError(f"不允许的状态迁移: {task.status} -> {new_status}")
        if new_status == "in_progress" and not task.acceptance:
            raise TaskError(f"任务 {task_id} 缺少 acceptance（验收命令与断言点），不能开工")
        if new_status == "superseded" and not human_confirmed:
            raise TaskError("superseded 必须人工确认（human_confirmed=True），Agent 不得自行作废任务")

        task.status = new_status
        if note:
            task.note = note
        self.save()
        return task

    def revise(self, task_id: str, new_title: str, new_acceptance: dict[str, Any],
               human_confirmed: bool = False) -> Task:
        """修订任务：生成新任务并把原任务标为 superseded。必须人工确认。"""
        if not human_confirmed:
            raise TaskError("修订任务必须人工确认（human_confirmed=True）")
        old = self.get(task_id)
        if old.status in TERMINAL_STATUS:
            raise TaskError(
                f"任务 {task_id} 已处于终态 {old.status}，不能再修订。"
                f"请直接新建任务（可用 {old.id}-r{old.revision + 1} 之类的 ID 保持可读）。"
            )
        new_id = f"{old.id}-r{old.revision + 1}"
        new_task = Task(
            id=new_id, title=new_title, status="pending",
            acceptance=new_acceptance, depends_on=list(old.depends_on),
            revision=old.revision + 1, supersedes=old.id,
        )
        self.add(new_task)
        self.change_status(old.id, "superseded",
                           note=f"被 {new_id} 替代", human_confirmed=True)
        return new_task

    def next_pending(self) -> Task | None:
        """取下一个可开工任务：pending 且依赖已 done。"""
        done_ids = {t.id for t in self.tasks if t.status == "done"}
        for task in self.tasks:
            if task.status != "pending":
                continue
            if all(dep in done_ids for dep in task.depends_on):
                return task
        return None

    def resumable(self) -> list[Task]:
        """列出可续跑的任务：因撞上限而停的，不包括验收失败的。

        为什么区分：撞上限（token / 轮次 / 单轮步数）说明任务本身没问题，
        只是配额不够，再给一轮就能继续；验收失败说明实现不对，
        再给额度也只是重复烧同样的钱。
        """
        return [t for t in self.tasks if t.can_resume]

    def summary(self) -> str:
        """终端用的一行统计。"""
        counts = {s: sum(1 for t in self.tasks if t.status == s) for s in VALID_STATUS}
        return " | ".join(f"{k}: {v}" for k, v in counts.items())
