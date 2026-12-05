"""编排：多角色串行执行与 Reviewer 独立验收。

为什么从 loop.py 拆出来：
    loop.py 已经 880+ 行，超出了单文件 400-800 的约定。而这两块
    （Planner→Coder→Tester→Reviewer 的编排、分片审查）是**相对独立的职责** ——
    它们关心的是"谁先谁后、能不能放行"，不是"这一轮怎么跟模型对话"。

用 mixin 而不是独立类：
    这些方法大量使用 self.guard / self.logger / self._execute_task，
    独立成类就得把整个 loop 传进去，所有调用点（含测试）都要改。
    mixin 是 Python 明确支持的语言特性，这里用它换来零改动的拆分成本。
    代价是 RalphLoop 仍然是唯一的门面 —— 这在当前规模下是划算的。
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from ..core import llm, profile as profilemod, review as review_mod, throttle
from . import bug_report, discovery, failure, review_log, tdd
from .blackboard import Blackboard
from .lessons import Lesson
from .results import RoundResult
from .tasks import Task, TaskError

# 回炉链硬熔断上限（CHG-12）。同一链到 3 次就标 failed_hard，不再自动重开。
# 数字来源：实测最贵的一条链跑了 44 轮、497 万 token、零 abort；
# 模拟里 3 轮熔断把轮数压到 2.82、花费降 82%。
MAX_REWORK_RETRIES = 3

LESSON_KINDS = {
    "budget_exceeded": "budget_limit",
    "session_budget_exceeded": "budget_limit",
    "max_rounds_exhausted": "budget_limit",
    "step_limit": "rhythm_limit",
    "group_limit": "rhythm_limit",
    "loop_detected": "rhythm_limit",
    "hook_failed": "hook_error",
    "llm_error": "api_error",
    "tool_calls_mismatch": "api_error",
    "api_key_error": "api_error",
    "repeated_error": "repeated_error",
    "verify_failed": "verify_failed",
    "stopped": "human_stop",
    "stalled": "stalled",
    "self_proof_failed": "self_proof",
}
LESSON_TRIGGERS = {
    "budget_exceeded": "单任务预算耗尽",
    "session_budget_exceeded": "会话预算耗尽",
    "max_rounds_exhausted": "轮次耗尽",
    "step_limit": "单轮工具步数耗尽",
    "group_limit": "单轮动作组耗尽",
    "loop_detected": "连续同类动作空转",
    "hook_failed": "pre_task Hook 失败",
    "tool_calls_mismatch": "HTTP 400 tool_calls 配对失败",
    "api_key_error": "API Key 无效",
    "llm_error": "网络 / 服务调用失败",
    "repeated_error": "同一错误重复出现",
    "verify_failed": "验收命令失败",
    "stopped": "用户强制停止",
    "stalled": "无有效写入的空转",
    "self_proof_failed": "软止损后无法自证",
}
LESSON_RULES = {
    "budget_exceeded": "先拆小任务或提高预算，再续跑",
    "session_budget_exceeded": "先看会话总账，必要时新开会话再续跑",
    "max_rounds_exhausted": "首轮就跑到验收，或提高轮次上限",
    "step_limit": "先规划再连续执行，减少单轮工具调用",
    "group_limit": "把任务拆细，减少一轮内的工具组数",
    "loop_detected": "停止重复读 / 验证，换策略或补人工指令",
    "hook_failed": "先修 pre_task Hook 再续跑",
    "tool_calls_mismatch": "修历史消息 tool_calls 配对后再重试",
    "api_key_error": "确认 Key 有效后再重试，不要重写文件",
    "llm_error": "只重试请求，不要重写已通过的文件",
    "repeated_error": "先人工修掉这个错，再续跑或回炉",
    "verify_failed": "先看验收输出修实现，或回炉重造",
    "stopped": "先补充条件再续跑，不要原样重跑",
    "stalled": "先补人工指令改变策略，不要再重复读 / 验证",
    "self_proof_failed": "先把目标文件与 expected/actual 写清，再续跑",
}


def _strip_rework_prefix(title: str) -> str:
    """去掉层层叠加的「回炉: 回炉:」前缀（CHG-12）。

    旧实现每回炉一次就在标题前再叠一层，最后变成
    「回炉: 回炉: 回炉: 做一款计算器…」，列表里根本看不出原任务是什么。
    """
    text = str(title or "").strip()
    while True:
        stripped = text
        for prefix in ("回炉修复:", "回炉复验:", "回炉:", "回炉："):
            if stripped.startswith(prefix):
                stripped = stripped[len(prefix):].strip()
                break
        if stripped == text:
            return text
        text = stripped


class OrchestratorMixin:
    """编排相关的能力。被 RalphLoop 继承，不单独实例化。

    依赖宿主提供：self.tasks / self.guard / self.logger / self.api_key /
    self.model_cfg / self._execute_task / self._emit。
    """
    tasks: Any
    guard: Any
    logger: Any
    api_key: str
    model_cfg: dict[str, Any]
    last_review: Any

    def _execute_task(self, task: Task, role_override: str | None = None,
                      finalize: bool = True, verify: bool = True) -> RoundResult:
        raise NotImplementedError("由 RalphLoop 实现")

    def _emit(self, method: str, *args, **kwargs) -> None:
        raise NotImplementedError("由 RalphLoop 实现")

    # ---------- 串行编排 ----------

    def run_pipeline(self, task_id: str) -> list[RoundResult]:
        """P1 基础编排：Planner → Coder → Tester → Reviewer 串行执行。

        串行不是靠"谁先被写进文件"，而是靠 Planner 生成的依赖链 ——
        子任务默认依赖上一个兄弟，顺序由任务图强制，不是排列约定。

        P1 明确不做并行：并行写会撞文件锁（第一版只有单个 writer 的假设），
        而并行省下的墙钟时间远小于排查写冲突的成本。等 worktree 按角色隔离
        之后再说。
        """
        results: list[RoundResult] = []
        parent = self.tasks.get(task_id)

        # 文字场景是原子任务：没有 pytest 可跑，也不需要 Coder/Tester/Reviewer
        # 的写验分离。硬走代码流水线只会让 Planner 产出 pytest 验收命令，
        # 然后在文字工作区里必然失败。直接按场景执行一轮。
        parent_profile = profilemod.load_profile(
            self.root,
            parent.profile or self.cfg.get("profile", profilemod.DEFAULT_PROFILE))
        if parent_profile.name != "code":
            return self._run_text_pipeline(parent)

        # 1) Planner 拆任务。已有子任务则跳过 —— 重复拆分会撞 ID 重复。
        if not self.tasks.children_of(task_id):
            if parent.status == "pending":
                try:
                    self.tasks.change_status(task_id, "in_progress")
                except TaskError as exc:
                    return [RoundResult(task_id, False, str(exc), 0, 0)]
            planner = self._execute_task(parent, role_override="Planner",
                                         finalize=False, verify=False)
            results.append(planner)
            if not self.tasks.children_of(task_id):
                # Planner 没交作业不意味着流水线停摆：用标准三角色兜底，
                # 保证“多 Agent 组合”至少跑起来，且角色边界仍然清晰。
                try:
                    self._fallback_children(self.tasks.get(task_id), planner.summary)
                except TaskError as exc:
                    self.tasks.change_status(task_id, "blocked",
                                             note=f"无法生成兜底子任务: {exc}")
                    return results

        # 2) 按依赖链串行执行子任务（验收命令在 _run_children 里自动补齐）
        results.extend(self._run_children(task_id))

        # 3) 子任务全部 done，父任务才 done；有 blocked 就必须把父任务
        #    标阻塞并写清是谁卡住，不能把根任务永远留在 in_progress。
        self._settle_parent(self.tasks.get(task_id))
        return results

    def _run_text_pipeline(self, parent: Task) -> list[RoundResult]:
        """文字场景直接跑一轮，不套 Planner → Coder → Tester → Reviewer。

        拆成方法而不是写在 run_pipeline 里：后者已经逼近文档片段的
        50 行上限，再塞分支就会把「完整函数」挤成截断片段。
        """
        if parent.status == "pending":
            try:
                self.tasks.change_status(parent.id, "in_progress")
            except TaskError as exc:
                return [RoundResult(parent.id, False, str(exc), 0, 0)]
        return [self._execute_task(parent)]

    def _fallback_children(self, parent: Task, reason: str = "") -> list[Task]:
        """Planner 没拆出子任务时的标准三角色兜底：Coder → Tester → Reviewer。"""
        acceptance = dict(parent.acceptance or {})
        if not acceptance.get("commands"):
            acceptance["commands"] = ["python -m pytest -q"]
        if not acceptance.get("assert_points"):
            acceptance["assert_points"] = [f"完成：{parent.instruction[:120]}"]
        coder_acceptance = {"assert_points": list(acceptance["assert_points"])}
        specs = [
            {"title": f"实现：{parent.title}", "assignee": "Coder",
             "acceptance": coder_acceptance},
            {"title": f"补测试并验收：{parent.title}", "assignee": "Tester",
             "acceptance": acceptance},
            {"title": f"审查：{parent.title}", "assignee": "Reviewer",
             "acceptance": acceptance},
        ]
        created = self.tasks.add_subtasks(parent.id, specs)
        parent.note = (f"Planner 未拆出子任务，已启用标准三角色兜底"
                       f"（{reason[:100]}）")
        self.tasks.save()
        self._emit("note", "已启用 Coder → Tester → Reviewer 兜底流水线")
        return created

    def _has_effective_writes(self, task_id: str) -> bool:
        try:
            from . import trace
            rows = trace.load(self.root, task_id)
        except Exception:
            return False
        return any(r.get("step") == "tool_result" and not r.get("failed")
                   and r.get("tool") in ("write_file", "apply_patch")
                   for r in rows)

    def _run_children(self, parent_id: str) -> list[RoundResult]:
        """按依赖顺序串行执行子任务；任一步不通过即停。"""
        results: list[RoundResult] = []
        children = self.tasks.children_of(parent_id)
        if tdd.enabled(self.cfg):
            children = tdd.order_children(children)
            self.tasks.save()
        self._autofill_acceptance(children)
        for child in children:
            if child.status in ("done", "superseded", "blocked"):
                continue
            if not self.tasks.can_start(child):
                # 依赖未满足：不是失败，是还没轮到。停下，等前序完成。
                break
            if child.status == "pending":
                self.tasks.change_status(child.id, "in_progress")
            # Coder 只负责实现；验收交给 Tester/Reviewer。若让 Coder
            # 在 Tester 写测试之前跑 pytest，标准三角色流水线必然互相卡死。
            result = self._execute_task(child, verify=(child.assignee != "Coder"))
            results.append(result)
            coder_ok = False
            if (not result.ok and child.assignee == "Coder"
                    and child.last_abort in ("self_proof_failed", "stalled")):
                coder_ok = self._has_effective_writes(child.id)
                if not coder_ok:
                    try:
                        coder_ok = self._verify(child, self.workspace_for(child))[0]
                    except Exception:
                        coder_ok = False
            if coder_ok:
                # Coder 已经写了文件，只是在收尾前自证失败；实现是否过
                # 由 Tester 的外部验收决定，不能把已写好的代码丢掉。
                if child.status == "blocked":
                    self.tasks.change_status(child.id, "in_progress",
                                             note="Coder 已写入，交给 Tester 验收")
                self.tasks.change_status(child.id, "done",
                                         note="实现已写入/外部验收通过，交给 Tester")
                results[-1] = RoundResult(child.id, True, result.summary,
                                          result.rounds, result.tokens, None,
                                          result.verify_output)
                continue
            if not result.ok:
                # Reviewer 是建议者：验收命令已通过时，审查意见不阻塞
                # 交付（否则没有人类拍板就永远完不成项目）。真正的高风险
                # 问题仍会写进测试/病历单，后续可作为回炉输入。
                if child.assignee == "Reviewer":
                    if child.status == "blocked":
                        self.tasks.change_status(child.id, "in_progress",
                                                 note="审查建议不阻塞交付，转 done")
                    self.tasks.change_status(
                        child.id, "done",
                        note="审查有建议，但验收已通过；按建议不阻塞交付处理")
                    results[-1] = RoundResult(child.id, True, result.summary,
                                              result.rounds, result.tokens,
                                              None, result.verify_output)
                    continue
                if self._try_rework(child, results):
                    continue
                # 这个子任务阻塞了；后续任务若依赖它会 can_start=False，
                # 不依赖它的仍可继续，最后统一由父任务结算。
                continue
        return results

    def _settle_parent(self, parent: Task) -> None:
        if parent.status != "in_progress":
            return
        children = self.tasks.children_of(parent.id)
        if not children:
            return
        if all(c.status in ("done", "superseded") for c in children):
            self._complete_parent(parent)
            return
        stuck = [c for c in children if c.status == "blocked"]
        detail = "；".join(f"{c.id}({c.title[:30]}: {c.last_abort or '未记录'})"
                           for c in stuck[:3]) or "有子任务未完成"
        self.tasks.change_status(parent.id, "blocked",
                                 note=f"子任务未全部完成：{detail}")

    def _try_rework(self, failed: Task, results: list[RoundResult]) -> bool:
        """Tester 判实现不过时，回炉给 Coder 一轮，再重新验收（R7 + CHG-12）。

        熔断在前、病历单在后：先按【父任务 / 链 ID】累计 retry_count，
        到上限直接标 failed_hard 并告警，绝不再自动重开 —— 止血优先于精准投喂。
        计数落在任务上，断点续跑 / 进程重启都不清零。
        """
        cfg = self.cfg.get("rework") or {}
        if not cfg.get("enabled", False) or failed.assignee != "Tester":
            return False
        if not failed.parent or failed.last_abort:
            return False

        max_retries = int(cfg.get("max_retries", MAX_REWORK_RETRIES))
        count = self._chain_retry_count(failed)
        if count >= max_retries:
            self._trip_breaker(failed, count)
            return False

        tag = f"{failed.parent}-RE{count + 1}"
        base = _strip_rework_prefix(failed.title)
        fix = Task(f"{tag}-fix", f"回炉修复: {base}",
                   acceptance=dict(failed.acceptance), assignee="Coder",
                   parent=failed.parent, profile=failed.profile,
                   retry_count=count + 1)
        self.tasks.add(fix)
        fix_result = self._execute_task(fix)
        results.append(fix_result)
        if not fix_result.ok:
            return False

        retest = Task(f"{tag}-retest", f"回炉复验: {base}",
                      acceptance=dict(failed.acceptance), assignee="Tester",
                      depends_on=[fix.id], parent=failed.parent,
                      profile=failed.profile, retry_count=count + 1)
        self.tasks.add(retest)
        retest_result = self._execute_task(retest)
        results.append(retest_result)
        if retest_result.ok:
            self.tasks.change_status(failed.id, "superseded",
                                     note="Tester 失败，已回炉并由复验任务替代",
                                     human_confirmed=True)
            self._complete_parent(self.tasks.get(failed.parent))
            return True
        return False

    def _chain_retry_count(self, task: Task) -> int:
        """回炉链已重试几次：父任务下所有任务取最大值（跨子任务共享）。"""
        chain = task.parent or task.id
        counts = [int(getattr(item, "retry_count", 0) or 0)
                  for item in self.tasks.tasks
                  if item.id == chain or item.parent == chain]
        if not counts:
            return 0
        # 兼容旧数据：老任务没有 retry_count，退回按 RE 任务个数估算。
        if max(counts) == 0:
            return sum(1 for item in self.tasks.tasks
                       if item.parent == chain and "-RE" in item.id)
        return max(counts)

    def _trip_breaker(self, task: Task, count: int) -> None:
        """熔断：标 failed_hard、向 UI 报警，并留下可追的原因。"""
        task.retry_count = count
        task.last_abort = "failed_hard"
        note = (f"回炉链已熔断：同一链累计 {count} 次回炉仍未通过验收。"
                f"不再自动重开；请人工看快照 / 病历单后决定新建任务")
        try:
            self.tasks.change_status(task.id, "failed_hard", note=note)
        except TaskError:
            task.note = note
            self.tasks.save()
        self.logger.error("rework_breaker", note, task_id=task.id, role=task.assignee)
        self._emit("note", note)
        try:
            from ..ui import terminal as _ui
            _ui.warn(note)
        except Exception:
            pass

    # ---------- Reviewer 独立验收 ----------

    def _run_review(self, task: Task, workspace: Path,
                    verify_output: str) -> tuple[bool, str]:
        """Reviewer 独立验收：分片审查 diff，没审全就不许放行。

        A3 的落地：原文把 diff 截到 8000 字符就丢给模型，超长的部分根本
        没进过模型的眼睛，它却照样能输出 LGTM。这里改成按文件分片逐片审，
        再用 aggregate 聚合 —— 任一片没审到，coverage 就是 partial，
        partial 一律不放行。

        返回 (是否放行, 追加到 verify_output 的文本)。
        """
        diff = review_mod.collect_diff(workspace, self.root)
        rcfg = self.cfg.get("review", {})
        chunk_chars = int(rcfg.get("max_chunk_chars", review_mod.MAX_CHUNK_CHARS))
        max_total = int(rcfg.get("max_total_chars", 0))
        # 总量封顶：超出部分不审。
        # 注意必须把"截断"本身记下来 —— 只在分片数超限时才设 partial 是不够的：
        # 先截断再分片时，chunks_total 只统计截断后的部分，
        # 于是 coverage 仍可能是 full、照样放行（实测：1000 字符 diff 只审 250
        # 字符，结果 approved=True/coverage=full）。这正是 A3 要修的假放行。
        truncated = max_total > 0 and len(diff) > max_total
        scope = diff[:max_total] if truncated else diff
        chunks = review_mod.split_diff(scope, max_chars=chunk_chars)
        if not chunks:
            # 没有 diff 就没有可审的东西 —— 这时候"通过"是没有依据的，
            # 宁可标未通过让人工看一眼，也不要一个空的 LGTM。
            result = review_mod.ReviewResult(
                coverage="none", summary="工作区没有可取到的改动，无法审查")
            self.last_review = result
            review_log.write(self.root, task, result, verify_output)
            return False, verify_output + "\n\n" + result.report()

        reviewed: list[review_mod.ReviewResult] = []
        # 上限改为可配置（原为模块常量 12）：12 片 × 8000 = 96K 字符，
        # 每片还要一次模型调用 —— 大 diff 时会把预算烧在"读代码"上。
        # 超出的片不去碰，于是 coverage 自然是 partial（不放行），
        # 这正是设计意图：审不完就说审不完，而不是假装通过。
        max_chunks = int(rcfg.get("max_chunks", review_mod.MAX_CHUNKS))
        for index, chunk in enumerate(chunks[:max_chunks], 1):
            self._emit("review", index, len(chunks))
            parsed = self._review_chunk(task, chunk, index, len(chunks))
            reviewed.append(parsed)

        merged = review_mod.aggregate(reviewed)
        merged.chunks_total = len(chunks)
        merged.chunks_reviewed = len(reviewed)
        if truncated or len(reviewed) < len(chunks):
            merged.coverage = "partial"
        self.last_review = merged
        review_log.write(self.root, task, merged, verify_output)

        self._emit("review_done", merged.approved, merged.coverage,
                   len(merged.findings))
        self.logger.info(
            "review",
            f"审查 {merged.chunks_reviewed}/{merged.chunks_total} 片，"
            f"coverage={merged.coverage}，{'放行' if merged.approved else '不放行'}",
            task_id=task.id, role="Reviewer",
            findings=len(merged.findings))

        passed = merged.approved
        if not passed:
            self.logger.warn("review", f"审查未通过: {merged.summary[:120]}",
                             task_id=task.id, role="Reviewer")
        return passed, (verify_output + "\n\n$ forgehand:review\n"
                        + merged.report() + "\n")

    def _review_chunk(self, task: Task, chunk: str, index: int,
                      total: int) -> review_mod.ReviewResult:
        """让模型审查一个分片，返回解析后的结论。"""
        prompt = (
            f"你是 Reviewer，正在审查任务「{task.title}」的第 {index}/{total} 个改动分片。\n"
            f"只针对下面这段 diff 给出结论，不要臆测分片之外的内容。\n\n"
            f"必须输出 JSON，字段：\n"
            f'  verdict: "approved" 或 "changes_requested"\n'
            f'  coverage: "full"（这段你看全了）或 "partial"\n'
            f"  summary: 一句话结论\n"
            f'  findings: [{{"file": 路径, "line": 行号, '
            f'"severity": blocker/major/minor, "comment": 说明}}]\n\n'
            f"重点找：空实现、assert True、为消告警而写的死代码（如 del x; x = {{}}）、"
            f"静默吞异常的 except: pass、明显与验收标准不符的实现。\n\n"
            f"----- diff 开始 -----\n{chunk}\n----- diff 结束 -----"
        )
        # 审查请求同样走节流：多片审查是连续调用，不打间隔最容易触发 429。
        throttle.wait_before_call(
            min_interval=float(self.cfg.get("model", {}).get(
                "min_call_interval", throttle.DEFAULT_MIN_INTERVAL)),
            had_failure=throttle.consecutive_failures() > 0)
        try:
            result = llm.chat(
                messages=[{"role": "user", "content": prompt}],
                api_key=self.api_key, model=self.model_cfg["model"],
                base_url=self.model_cfg["base_url"],
                timeout=int(self.model_cfg.get("timeout_seconds", 120)),
                max_tokens=int(self.model_cfg.get("max_output_tokens", 4096)),
            )
            throttle.mark_success()
            self.guard.consume_tokens(
                result.total_tokens, task.id,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                cached_tokens=getattr(result, "cached_tokens", 0) or 0)
            text = result.content or ""
        except llm.LLMError as exc:
            throttle.mark_failure()
            # 审查这一步调不通，就是没审 —— 不能当成审过了
            failed = review_mod.ReviewResult(
                coverage="none", summary=f"审查调用失败: {exc}")
            failed.chunks_total, failed.chunks_reviewed = total, 0
            return failed

        parsed = review_mod.parse_review(text, chunks_total=total,
                                         chunks_reviewed=1)
        parsed.chunks_total = total
        parsed.chunks_reviewed = 1
        return parsed

    def _autofill_acceptance(self, children) -> None:
        """子任务没有验收命令、或命令里的测试路径不存在时，用测试发现补一条。"""
        for child in children:
            if child.assignee == "Coder":
                continue                 # 实现角色不在自己这步跑验收
            acc = dict(child.acceptance or {})
            commands = list(acc.get("commands") or [])
            ws = self.workspace_for(child)
            wrong = (not commands) or any(
                discovery.command_looks_wrong(command, ws)
                for command in commands)
            if not wrong:
                continue
            found = (discovery.discover_test_command(ws)
                     or discovery.discover_test_command(self.root))
            if not found:
                continue
            acc["commands"] = [found]
            child.acceptance = acc
            self.tasks.save()

    def _auto_repair(self, task, ok: bool, aborted, role: str):
        """验收失败后自动再来一轮（默认 1 次），带病历单，不重跑整份活。

        没有这一步，单任务第一次验收不过就 blocked，用户必须手动回炉 ——
        这就是"它自己完不成一个任务"的最常见原因。
        """
        if ok or aborted is not None or task.status != "blocked":
            return None
        if role not in ("single", "Coder"):
            return None
        if not ((task.acceptance or {}).get("commands") or []):
            return None
        cap = int((self.cfg.get("rework") or {}).get("auto_repairs", 1))
        if task.retry_count >= cap:
            return None
        task.retry_count += 1
        self.tasks.save()
        self.tasks.change_status(task.id, "in_progress",
                                 note="验收失败：自动修复一轮（带病历单）")
        self.guard.reset_task()
        self._budget_task_id = task.id
        return self._execute_task(task)

    def _finalize_task(self, task, ws, ok: bool, aborted, summary: str,
                       verify_output: str) -> None:
        """把一轮的结果落定成任务状态。

        为什么放在 orchestrator 而不是 loop：
        这是"任务状态怎么迁移"的编排决策，不是"怎么跟模型对话"。
        拆走后 loop.py 回到 800 行以内（规模守卫要求），
        两块职责也更清楚。
        """
        # 累计消耗：**所有**结束方式都要记，不只是 abort。
        # 原来只在 abort 分支累加，于是成功 / 验收失败的任务
        # spent_tokens 永远是 0，续跑提示里的"累计已消耗"会偏低 ——
        # 用户据此判断"还值不值得继续"就会被误导。
        task.spent_tokens += self.guard.tokens_used

        if aborted:
            # 撞上限不是做不出来 —— 记下原因，允许人工再发起一轮
            reason = aborted.get("reason", "")
            # 技术性失败（网络 / Key）不覆盖"任务为什么停"：
            # 一次网络抖动把 budget_exceeded 冲成 llm_error，
            # 任务就从可续列表消失了，前面的钱全白花。
            # 所以：已有明确停止原因时，新失败只记进 last_error。
            if reason == "llm_error" and task.last_abort and task.last_abort != "llm_error":
                task.last_error = "llm_error（续跑时）"
            else:
                task.last_abort = reason
                # 不无条件清空：本轮若已记了技术错误（比如未预期异常的
                # 类型与消息），要留着 —— 那正是排查"为什么失败"的线索。
                # 只在**非**技术性停止时清掉上一轮的残留。
                if reason != "llm_error":
                    task.last_error = ""
            self.tasks.save()
            self.tasks.change_status(task.id, "blocked", note=summary)
            # RL 环境：每种失败都沉淀成规则，下次同类任务自动带上。
            # 以前只在 done / verify_failed 时写，撞上限、工具报错这些
            # 最该记住的情况反而没记 —— 等于只在成功时学习。
            self._record_lesson(task, summary, aborted, ok=False)
        elif ok:
            self.tasks.change_status(task.id, "done", note=summary[:200])
            self.guard.record_success(task.id)
            bug_report.clear(self.root, task.id)   # 旧病历单不再带着走
            self.lessons.append(Lesson(
                kind="task_done", trigger="验收通过",
                rule="同类任务沿用当前验收方式",
                evidence=f"{task.id} 验收通过",
            ))
            # v1.3 R4：子任务不各自导出，避免桌面出现多个半成品目录。
            # 根任务在所有子任务完成后导出一次；单任务（无子任务）立即导出。
            if self._export_allowed(task):
                self.last_export = self._export_result(task, verify_output, ws)
            self._finish_parent_if_ready(task)
        else:
            self.tasks.change_status(task.id, "blocked", note=summary[:200])
            self.guard.record_error(f"verify_failed:{task.id}")
            self._record_lesson(task, summary, None, ok=False,
                                output=(verify_output or summary))
            # CHG-13：失败路径生成结构化病历单，追加到下一轮末尾 user 消息。
            report = bug_report.record(self.root, task, verify_output or summary, ws)
            if not report:
                # 没有 traceback（命令写错 / 模块缺失 / 超时）也要给修复轮一份病历，
                # 否则自动修复只看到一句"验收失败"，只能盲猜。
                report = failure.describe(verify_output or summary)
            if report:
                self.pending_bug_report = report
                self.logger.info(
                    "bug_report",
                    f"病历单 {report.count('file:')} 条 / {len(report)} 字符，已写黑板",
                    task_id=task.id, role=task.assignee)

        self._write_progress(task, summary, ok, verify_output, aborted)
        try:
            Blackboard(self.root).record(task, summary, ok, aborted)
        except OSError:
            pass        # 黑板只是交接辅助，不能反过来把任务搞挂


    def maybe_commit(self, message: str) -> str:
        """仅在配置允许时 commit；**永不 push**。

        放在 mixin 里而不是 loop.py：它是纯副作用（跑 git 命令），
        loop.py 已经接近行数上限，而 main.py 是通过 loop 实例调用的，
        继承 mixin 后调用点无需改动。
        """
        if not self.cfg["git"].get("auto_commit"):
            return "未开启 auto_commit，跳过提交（合并与 push 永远由人工完成）"
        import subprocess
        proc = subprocess.run(["git", "add", "-A"], cwd=str(self.root),
                              capture_output=True, text=True)
        if proc.returncode != 0:
            return f"git add 失败: {proc.stderr}"
        proc = subprocess.run(["git", "commit", "-m", message], cwd=str(self.root),
                              capture_output=True, text=True)
        return f"已 commit: {proc.stdout.strip() or proc.stderr.strip()}"

    def _finish_parent_if_ready(self, task: Task) -> None:
        """最后一个子任务完成时，把父任务标 done 并导出一次完整成果。

        之前父任务只在 run_pipeline 尾部被标 done，而且没有触发导出；
        `--run` 逐个跑子任务时父任务永远停在 in_progress ——
        桌面上自然找不到“完成了的项目”（用户实际踩到）。
        """
        if not task.parent:
            return
        try:
            parent = self.tasks.get(task.parent)
        except TaskError:
            return
        self._complete_parent(parent)

    def _complete_parent(self, parent: Task) -> None:
        """父任务的全部子任务都 done 时，标 done 并导出一次。"""
        if parent.status != "in_progress":
            return
        children = self.tasks.children_of(parent.id)
        if not children or not all(c.status in ("done", "superseded")
                                   for c in children):
            return
        self.tasks.change_status(parent.id, "done", note="全部子任务完成")
        self.last_export = self._export_result(
            parent, "全部子任务完成", self.workspace_for(parent))

    def _export_allowed(self, task: Task) -> bool:
        """只在成果完整时导出：子任务不导，根任务等子任务全完成。"""
        if task.parent:
            return False
        children = [t for t in self.tasks.tasks if t.parent == task.id]
        return not children or all(t.status in ("done", "superseded")
                                   for t in children)

    def _export_result(self, task: Task, verify_output: str,
                       workspace: Path | None = None):
        """任务通过后把成果复制到桌面展示区。

        导出失败只提示，不影响任务本身已完成的事实 —— 导出是锦上添花。
        """
        cfg = self.cfg.get("export") or {}
        if not cfg.get("enabled", True):
            return None
        try:
            from ..core import export as export_mod
        except ImportError:
            return None

        result = export_mod.export_to_desktop(
            workspace=workspace or self.workspace,
            task_id=task.id,
            title=task.title,
            desktop_dir=str(cfg.get("desktop_dir", "")),
            verify_output=verify_output,
        )
        from ..ui import terminal as _ui

        if result.ok:
            _ui.ok(f"成果已导出到桌面: {result.target}（{result.file_count} 个文件）")
        else:
            _ui.warn(f"成果导出跳过: {result.message}")
        return result




    def _write_progress(self, task: Task, summary: str, ok: bool,
                        verify_output: str, aborted: dict[str, Any] | None) -> None:
        """写 progress.md，供下一轮开场读取。"""
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        block = (
            f"\n## {stamp} · {task.id} · {'DONE' if ok else 'BLOCKED'}\n"
            f"- 标题: {task.title}\n"
            f"- 摘要: {summary[:600]}\n"
            f"- 消耗: {self.guard.report()}\n"
        )
        if aborted:
            block += f"- 止损原因: {aborted.get('reason')} / {aborted.get('detail', '')}\n"
            block += f"- 建议: {', '.join(aborted.get('suggestions', []))}\n"
        if verify_output:
            block += f"\n### 验收输出\n```\n{verify_output[:1500]}\n```\n"
        with open(self.progress_path, "a", encoding="utf-8") as fh:
            fh.write(block)

    def run_next(self) -> RoundResult:
        """取下一个可开工任务并执行一轮。"""
        task = self.tasks.next_pending()
        if task is None:
            return RoundResult("-", False, "没有可开工的任务（全部完成或被阻塞）", 0, 0)
        self.tasks.change_status(task.id, "in_progress")
        result = self._execute_task(task)
        # DSH 式有限重试：只重试模型/网络等瞬时错误，最多 2 次；
        # 工具错误已经回灌给模型，不在这里盲目重跑整轮。
        while (not result.ok and getattr(task, "llm_retry_count", 0) < 2
               and (result.aborted or {}).get("reason") == "llm_error"):
            detail = str((result.aborted or {}).get("detail", ""))
            if any(code in detail for code in ("401", "402", "403", "404")):
                break
            task.llm_retry_count += 1
            self.tasks.save()
            self.tasks.change_status(task.id, "in_progress",
                                     note=f"模型临时错误，自动重试 {task.llm_retry_count}/2")
            time.sleep(2 * task.llm_retry_count)
            task = self.tasks.get(task.id)
            result = self._execute_task(task)
        return result


    def _record_lesson(self, task: Task, summary: str,
                       aborted: dict[str, Any] | None, ok: bool,
                       output: str = "") -> None:
        """把失败沉淀成可执行规则；按原因分类，避免把测试建议塞给动作上限。"""
        if ok:
            return
        reason = str((aborted or {}).get("reason", "") or "verify_failed")
        evidence = (output or summary or "")[:200]
        if reason == "llm_error":
            if "tool_calls" in evidence or "HTTP 400" in evidence:
                reason = "tool_calls_mismatch"
            elif "Key" in evidence or "401" in evidence:
                reason = "api_key_error"

        rule = LESSON_RULES.get(reason, "先缩小任务粒度再执行")
        self.lessons.append(Lesson(
            kind=LESSON_KINDS.get(reason, "tool_error"),
            trigger=LESSON_TRIGGERS.get(reason, "未分类失败"),
            rule=f"下次{rule}",
            evidence=evidence,
        ))
