"""轮内辅助：read 判重、动作记账、节奏止损。被 RalphLoop 继承。

拆出来是为了不把 loop.py 推过 800 行：这里只做“记录与查表”，
真正的循环仍在 loop._run_one_round 里，两者职责边界清楚。
"""
from __future__ import annotations

import time
from pathlib import Path

from ..core import hooks, instrument, sandbox
from ..core.costing import CallCost
from ..core.guard import BudgetExceeded
from ..core.rhythm import GROUP_SIZE, content_hash, read_target
from ..core.tools import (KIND_READ, KIND_WRITE, _is_binary_asset, classify)
from .blackboard import Blackboard
from .snapshot import build as build_snapshot
from .snapshot import load as load_snapshot
from .snapshot import save as save_snapshot

# 探测脚本名：写完又删、或只为"看看状态"的临时文件不算有效写入（v1.9）。
_PROBE_PREFIXES = ("_selfcheck", "_tmp", "tmp_", "_probe", "probe_",
                   "scratch_", "_scratch")


def _is_probe_path(rel: str) -> bool:
    name = Path(str(rel).replace("\\", "/")).name.lower()
    return name.startswith(_PROBE_PREFIXES)


def _path_in_targets(rel: str, ctx) -> bool:
    """写入是否落在当前角色的可写路径里；没有声明就不额外限制。"""
    allowed = getattr(ctx, "allowed_write_paths", None) or []
    if not allowed:
        return True
    rel_posix = str(rel).replace("\\", "/").lstrip("./")
    return any(rel_posix == prefix.strip("/")
               or rel_posix.startswith(prefix.replace("\\", "/").strip("/") + "/")
               for prefix in allowed)


def _extract_proof(args: dict) -> dict:
    intent = (args or {}).get("intent")
    if not isinstance(intent, dict):
        return {}
    return {key: str(intent.get(key) or "").strip()
            for key in ("target_file", "change", "evidence")}


def _proof_problem(proof: dict) -> str:
    """自证三字段的硬校验：缺一项、探针路径、空话，一律判失败。"""
    if not proof:
        return "没有 intent 字段"
    target = proof.get("target_file", "")
    change = proof.get("change", "")
    evidence = proof.get("evidence", "")
    if not target:
        return "缺 target_file"
    if _is_probe_path(target):
        return "target_file 是探测/临时文件"
    if not change or len(change) < 6:
        return "change 太短，没写具体改什么"
    if any(word in change for word in ("确认状态", "检查一下", "看看", "再确认")):
        return "change 是空话（继续确认状态）"
    if not evidence or (":" not in evidence and "expected" not in evidence
                        and "actual" not in evidence and "FAILED" not in evidence):
        return "evidence 缺锚点（file:line / expected / actual）"
    return ""


def _lesson_auto_finish(self, reason: str) -> None:
    _lesson_auto_finish_impl(self, reason)


class RoundSupportMixin:
    """一轮内的判重与记账。"""

    def _log_tool_call(self, tool_name: str, args: dict, ctx,
                       dup: bool = False) -> None:
        """每条工具调用记一行（CHG-14），工作台与 --cost 都从这拿数据。

        dup 由 step_cache 判定（本轮同内容重复读），delta 由工具层回填，
        intent 只作说明、不参与判定 —— 三个口径各自独立，不互相污染。
        """
        if dup:
            from ..core.tools import _audit

            _audit(ctx, tool_name, args, "内容已在上文", 0, dup=True)
        meta = dict(getattr(ctx, "last_meta", {}) or {})
        if meta.get("tool") != tool_name:
            meta = {"tool": tool_name, "kind": classify(tool_name), "hole": ""}
        meta.setdefault("kind", classify(tool_name))
        meta["dup"] = bool(dup)
        meta["intent"] = instrument.intent_text(args or {})
        if getattr(self, "_tool_events", None) is None:
            self._tool_events = []
        self._tool_events.append({"tool": meta.get("tool", ""),
                                  "kind": meta.get("kind", ""),
                                  "effective": bool(meta.get("effective"))})
        logger = getattr(self, "logger", None)
        if logger is not None:      # 单测里 loop 可能没跑 __init__（无 logger）
            logger.info("tool_call", instrument.format_event(meta),
                        task_id=getattr(self, "_current_task_id", ""),
                        role=getattr(ctx, "role", ""),
                        **instrument.event_data(meta))
        self._append_memory_event(meta)

    def _append_memory_event(self, meta: dict) -> None:
        """事件流是三层记忆的唯一写入口（v1.8 §5）。

        内存里只留渲染用的短事件；原文值（文件内容、工具输出）不落这里 ——
        它们在 .harness/progress 与 .agent_logs 里，事件只记"发生过什么"。
        """
        from ..core import memory

        root = getattr(self, "root", None)
        if root is None:      # 单测里 loop 可能没跑 __init__
            return
        data = instrument.event_data(meta)
        try:
            memory.append_event(root, getattr(self, "_current_task_id", ""), {
                "round": int(getattr(self.guard, "rounds_used", 0) or 0),
                "kind": data.get("kind", ""),
                "tool": data.get("tool", ""),
                "file": data.get("file", ""),
                "hole": data.get("hole", ""),
                "delta_add": data.get("delta_add", 0),
                "delta_del": data.get("delta_del", 0),
                "hash": data.get("hash", ""),
                "dup": data.get("dup", False),
                "effective": data.get("effective", False),
                "failed": data.get("failed", False),
                "chars": data.get("chars", 0),
                "intent": str(meta.get("intent", ""))[:120],
            })
        except Exception:   # 记忆是辅助，任何异常都不能把任务搞挂
            pass

    def _log_llm_call(self, result, task, role: str = "",
                      elapsed_ms: int = 0) -> None:
        """per-call 埋点：轮级汇总看不出"钱花在哪一步"。

        有了每次调用的 prompt / completion / 命中数 / 耗时，才能拿 A/B 数据
        说话，而不是凭"感觉省了"。这与轮级汇总并存，不替换。
        """
        self.stats.add(CallCost(
            role=role, model=getattr(result, "model", ""),
            prompt_tokens=getattr(result, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(result, "completion_tokens", 0) or 0,
            cached_tokens=getattr(result, "cached_tokens", 0) or 0,
            total_tokens=getattr(result, "total_tokens", 0) or 0,
            ts=time.time(), elapsed_ms=int(elapsed_ms or 0),
            round_no=int(getattr(self.guard, "rounds_used", 0) or 0),
        ))
        logger = getattr(self, "logger", None)
        if logger is None:
            return
        logger.info(
            "llm_call",
            f"prompt={result.prompt_tokens} completion={result.completion_tokens} "
            f"cached={result.cached_tokens}",
            task_id=getattr(task, "id", ""), role=role,
            prompt=result.prompt_tokens,
            completion=result.completion_tokens,
            cached=result.cached_tokens,
        )

    def _write_memory(self, task, ok: bool, aborted, verify_output: str,
                      elapsed_ms: int) -> None:
        """轮末落三层记忆：追加事件已实时写，这里补一轮摘要与全局视图。

        全部由本地拼装完成，**不调模型**（v1.8 §3：1562 次调用 ≈ 97 分钟）。
        失败也只吞掉异常：记忆是辅助，不能反过来把任务搞挂。
        """
        from ..core import memory
        from . import bug_report

        if getattr(self, "root", None) is None:   # 单测里 loop 可能没跑 __init__
            return
        try:
            record = memory.build_round_record(
                task_id=task.id,
                round_no=int(getattr(self.guard, "rounds_used", 0) or 0),
                ok=ok,
                reason=str((aborted or {}).get("reason", "") or ""),
                segments=(self._round_rhythm.sequence()
                          if getattr(self, "_round_rhythm", None) else ""),
                writes=list(getattr(self, "_round_writes", []) or []),
                thinking=str(getattr(self, "_last_thinking", "") or ""),
                verify=str(getattr(self, "_last_verify", "") or verify_output),
                assert_line=bug_report.headline(verify_output or ""),
                tokens=int(getattr(self.guard, "tokens_used", 0) or 0),
                elapsed_ms=int(elapsed_ms or 0),
                hash_of=(getattr(self.last_ctx, "last_meta", {}) or {}).get("hash", ""),
            )
            if memory.append_round(self.root, record):
                memory.update_project_view(self.root, record)
        except Exception:   # 记忆是辅助，任何异常都不能把任务搞挂
            pass

    def _start_soft_stop(self, ctx, rhythm) -> None:
        """stalled 第一次：注入证据 + 要求自证，放行一小（v1.9 软止损）。

        这不是"多给一轮"，而是把上一轮缺的东西补进**同一轮**：
        病历单（file:line / expected / actual）+ 下一步自证三字段。
        """
        self._soft_stop_used = True
        self._awaiting_proof = True
        self._soft_deadline = rhythm.calls + GROUP_SIZE
        self._soft_write_mark = rhythm.effective_writes
        evidence = str(getattr(self, "_last_verify", "") or "").strip()
        report = str(getattr(self, "pending_bug_report", "") or "").strip()
        lines = ["[软止损 · 先给证据再动手]",
                 "本轮连续多组没有有效写入（目标文件一个字节没动），"
                 "不要再跑全量测试确认状态，也不要写自检脚本再删掉。"]
        if report:
            lines.append(report[:600])
        elif evidence:
            lines.append("上次验收：" + evidence[:400])
        lines += [
            "下一步这次工具调用必须在 intent 里带三个字段：",
            '  {"intent": {"target_file": "要改的文件", '
            '"change": "具体改哪一行/改成什么", '
            '"evidence": "依据哪条报错(file:line / expected / actual)"}}',
            f"填不出、或 target_file 不在可写路径、或 change 写成「继续确认状态」，"
            f"直接硬止损；放宽 {GROUP_SIZE} 次工具调用后仍无有效写入也会硬止损。",
        ]
        self.history.append({"role": "user", "content": "\n".join(lines)})
        self._emit("note", "软止损：已注入病历单，等待一次自证")
        task = getattr(self, "_current_task", None)
        if task is not None:
            self._capture_snapshot(task, "stalled_soft")

    def _consume_self_proof(self, args: dict) -> None:
        """软止损后的第一次调用：校验 intent 三字段；不合格直接硬止损。"""
        if not getattr(self, "_awaiting_proof", False):
            return
        proof = _extract_proof(args)
        problem = _proof_problem(proof)
        self._awaiting_proof = False
        if not problem:
            # 自证通过 = 真正放行窗口：清零空转计数，别在第 9 步立刻再 stalled。
            rhythm = getattr(self, "_round_rhythm", None)
            if rhythm is not None:
                rhythm.dry_steps = 0
        if problem:
            self._round_proof = {"failed": True, "reason": problem}
            raise BudgetExceeded(self.guard.abort(
                "self_proof_failed",
                detail=(f"软止损后没有给出可执行的自证：{problem}。"
                        f"请在下一次续跑时先写清 target_file / change / evidence")))
        self._round_proof = proof
        self._emit("note", f"自证通过：{proof['target_file']} · {proof['change'][:40]}")

    def _run_task_hook(self, stage: str, task, workspace) -> tuple[bool, str]:
        cfg = self.cfg.get("hooks") or {}
        if not cfg.get("enabled", True):
            return True, ""
        return hooks.run(self.root, stage, workspace, task.id,
                         timeout=int(cfg.get("timeout_seconds", 30)))

    def _blackboard_text(self) -> str:
        """把黑板三栏压进动态层；没有内容就不加，避免占 token。"""
        try:
            data = Blackboard(self.root).read()
        except OSError:
            return ""
        sections = []
        for name, lines in data.items():
            meaningful = [ln for ln in lines if ln and ln != "（暂无）"]
            if meaningful:
                sections.append(f"### {name}\n" + "\n".join(meaningful[-4:]))
        return "\n\n## 黑板\n" + "\n".join(sections) if sections else ""

    def _begin_round(self, task, ctx) -> None:
        """建立本轮 history 与节奏/判重状态。"""
        from ..core.rhythm import RoundRhythm, StepCache

        self.history = [
            {"role": "system", "content": self._system_prompt(task, ctx.role)},
            {"role": "user", "content": "请开始执行上述任务。需要时先读现状；"
                                        "验收一旦通过就立刻 finish，不要为了“再确认”重复读同一文件。"},
        ]
        self._round_rhythm = RoundRhythm()
        self._step_cache = StepCache()
        self._round_abort = ""
        self._round_reads: dict[str, dict] = {}
        self._round_writes: list[str] = []
        # v1.9 止损：按文件累计净 delta + 一步自证 + 软/硬两段
        self._round_net: dict[str, int] = {}
        self._round_hashes: dict[str, str] = {}
        self._round_proof: dict = {}
        self._awaiting_proof = False
        self._soft_stop_used = False
        self._pending_soft_ctx = None
        self._soft_deadline = 0
        self._soft_write_mark = 0
        self._last_thinking = ""
        self._last_verify = ""
        self._tool_events = []
        if getattr(self, "pending_resume_snapshot", ""):
            # v1.3：快照只追加到末尾 user 消息，不插 system、不改写历史。
            self.history.append({"role": "user",
                                 "content": self.pending_resume_snapshot})
            self.pending_resume_snapshot = ""
        if getattr(self, "pending_bug_report", ""):
            # CHG-13：病历单也追加在**末尾 user**消息 —— 进 system 会打碎
            # 逐字节稳定的前缀（模拟里成本 3.00×，追加 user 尾部是 1.46×）。
            self.history.append({"role": "user",
                                 "content": self.pending_bug_report})
            self.pending_bug_report = ""

    def _read_target(self, ctx, rel: str) -> Path:
        target = read_target(ctx.workspace, rel)
        if not target.is_file() and ctx.cache is not None:
            name = Path(rel.replace("\\", "/")).name
            if name.startswith("ext-"):
                target = ctx.cache.dir / name
        return target

    def _read_shortcut(self, ctx, tool_name: str, args: dict) -> str | None:
        """同一轮内“内容未变”的 read_file 直接回短提示，不再读全文。"""
        if tool_name != "read_file" or getattr(self, "_step_cache", None) is None:
            return None
        rel = str(args.get("path", "") or "")
        if not rel or _is_binary_asset(rel) or sandbox.is_sensitive(rel):
            return None
        target = self._read_target(ctx, rel)
        status = "success" if target.is_file() else "missing"
        digest = content_hash(target) if status == "success" else "missing"
        # 成功读取按**内容哈希**判重，不把 path 放进键：同一份文件每次外置
        # 会得到不同的 ext-* 文件名，带 path 判重会全部漏掉（真实日志）。
        # 失败仍按 path 记，避免不同缺失路径被合并成一句话。
        key_args = args if status == "missing" else {}
        return self._step_cache.check("read_file", key_args, digest, status)

    def _record_activity(self, tool_name: str, args: dict, output: str,
                         ctx) -> None:
        """给节奏计数器与快照索引记一笔。

        v1.9 的有效写入判据收紧成三条（任一不满足就不算）：
          1. 净 delta ≠ 0：同一文件本轮 +N 与 -M 相抵后仍非零
             （排除"写完自检脚本又删掉"）；
          2. 不在探测文件名里：`_selfcheck_* / _tmp_* / probe_*` 一律不算；
          3. 内容有变化：内容相同的重写 delta 就是 0。
        只看 kind==WRITE 会被 +0 -0 钻空子，这就是截图里 8 步零写入的原因。
        """
        rhythm = getattr(self, "_round_rhythm", None)
        if rhythm is None:
            return
        meta = dict(getattr(ctx, "last_meta", {}) or {})
        if meta.get("tool") != tool_name:
            # 走 step_cache 捷径时工具没执行，last_meta 还是上一次调用的。
            meta = {"tool": tool_name, "kind": classify(tool_name)}
        kind = meta.get("kind") or classify(tool_name)
        rel = str(meta.get("file") or args.get("path", "") or "")
        add = int(meta.get("delta_add", 0) or 0)
        delete = int(meta.get("delta_del", 0) or 0)
        net = None
        if rel:
            net = int(getattr(self, "_round_net", {}).get(rel, 0)) + add - delete
            self._round_net[rel] = net
        effective = bool(
            (add or delete)
            and rel
            and not _is_probe_path(rel)
            and _path_in_targets(rel, ctx)
            and (net != 0 if net is not None else True)
        )
        # 第三判据：指纹真的变了（同内容重写即使 delta 算出非零也不算有效写入）。
        digest = str(meta.get("hash") or "")
        if effective and digest:
            previous = getattr(self, "_round_hashes", {}).get(rel)
            if previous is not None and previous == digest:
                effective = False
            self._round_hashes[rel] = digest
        if effective and rel:
            task = getattr(self, "_current_task", None)
            workspace = getattr(ctx, "workspace", None)
            if task is not None and workspace is not None:
                from . import versions

                try:
                    versions.record(self.root, task.id, workspace, rel)
                except Exception as exc:  # 版本归档是辅助功能，失败不能打断任务
                    self._emit("warn", "版本归档失败",
                               {"error": f"{type(exc).__name__}: {exc}"})
        # 软止损后的一小组：到点仍无有效写入就转硬止损。
        if (getattr(self, "_soft_stop_used", False)
                and not getattr(self, "_awaiting_proof", False)
                and rhythm.calls >= getattr(self, "_soft_deadline", 0)
                and rhythm.effective_writes <= getattr(self, "_soft_write_mark", 0)):
            self._round_abort = "stalled"
            return
        reason = rhythm.record(tool_name, effective_write=effective)
        if reason == "stalled" and not getattr(self, "_soft_stop_used", False):
            # 主刹车第一次触发：先给证据、放行一小，不直接收尾（v1.9）。
            # 注入必须等到 tool 消息 append 之后，否则历史顺序会变成
            # assistant(tool_calls) → user(软止损) → tool，下一次压缩会把
            # 真实工具结果当孤儿丢掉（CHG-27 回归的根因）。
            self._pending_soft_ctx = ctx
            reason = None
        if reason:
            self._round_abort = reason

        rel = str(meta.get("file") or args.get("path", "") or "")
        reads = getattr(self, "_round_reads", None)
        writes = getattr(self, "_round_writes", None)
        if kind == KIND_READ and tool_name == "read_file" and rel and reads is not None:
            target = self._read_target(ctx, rel)
            if target.is_file():
                reads[rel] = {
                    "chars": target.stat().st_size,
                    "sha": content_hash(target),
                }
        elif kind == KIND_WRITE and rel and writes is not None and effective:
            writes.append(rel)
        elif tool_name == "run_tests":
            self._last_verify = output[:400]

    def _cleanup_ext(self, ctx) -> None:
        """清理本轮外置文件；索引已进快照，全文不再需要（v1.3 R4 / CHG-18）。

        顺序固定：停 → 写快照 → 落盘 → 清缓存 → 收尾，异常也走 finally。
        删的是 .agent_cache 里本任务登记的 ext-*.txt 副本，
        索引（路径 + 内容哈希）保留，供续跑 B 方案逐条比对；
        用户放进 assets/ 的素材不在此列 —— 那不是缓存。
        """
        removed = 0
        task_id = str(getattr(ctx, "task_id", "") or "")
        cache = getattr(ctx, "cache", None)
        if cache is not None and task_id and hasattr(cache, "cleanup_task"):
            try:
                removed = cache.cleanup_task(task_id)
            except OSError:
                removed = 0
        for path in list(getattr(ctx, "task_ext_files", set())):
            try:
                Path(path).unlink()
            except OSError:
                pass
        getattr(ctx, "task_ext_files", set()).clear()
        self.logger.info("cache_cleanup",
                         f"清理本任务外置副本 {removed} 个，索引保留",
                         task_id=task_id)

    def _capture_snapshot(self, task, reason: str) -> None:
        """止损时先写快照，再让上层改任务状态。

        顺序固定：停 → 生成快照 → 落盘 → 清缓存 → 收尾。
        快照只记客观事实，引导由 snapshot.prepare_for_resume 在下一轮生成。
        """
        previous = load_snapshot(self.root, task.id) or {}
        reads = dict(previous.get("reads") or {})
        reads.update(getattr(self, "_round_reads", {}))
        writes = list(dict.fromkeys(
            list(previous.get("writes") or []) + list(getattr(self, "_round_writes", []))))
        payload = build_snapshot(
            task, reason,
            rhythm=getattr(self, "_round_rhythm", None),
            reads=reads,
            writes=writes,
            thinking=getattr(self, "_last_thinking", ""),
            verify=getattr(self, "_last_verify", ""),
            spent_tokens=task.spent_tokens + self.guard.tokens_used,
            proof=getattr(self, "_round_proof", None),
        )
        save_snapshot(self.root, task.id, payload)

    def _group_limit_finish(self) -> str | None:
        """12 组用尽：强制收尾，但交给验收判真假，而不是直接判 blocked。"""
        if self._round_abort != "group_limit":
            return None
        self._round_abort = ""
        self._emit("note", "达到单轮 12 组动作上限，强制收尾并进入验收。")
        return "达到单轮 12 组动作上限，已强制收尾，交由验收判断。"

    def _raise_if_round_abort(self) -> None:
        if not self._round_abort:
            return
        reason, self._round_abort = self._round_abort, ""
        raise self._rhythm_abort(reason)

    def _rhythm_abort(self, reason: str) -> BudgetExceeded:
        labels = {
            "loop_detected": "连续 3 组全满且同类，判定为空转并强制收尾",
            "group_limit": "单轮 12 组动作已用尽，强制收尾",
        }
        label = labels.get(reason, "执行节奏触发止损")
        return BudgetExceeded(self.guard.abort(
            reason=reason,
            detail=f"{label}；段序列: {self._round_rhythm.sequence()}",
        ))


    def _flush_soft_stop(self) -> None:
        """工具消息 append 之后再注入软止损，保证 tool 紧跟 assistant。"""
        ctx = getattr(self, "_pending_soft_ctx", None)
        if ctx is None:
            return
        self._pending_soft_ctx = None
        rhythm = getattr(self, "_round_rhythm", None)
        if rhythm is not None:
            self._start_soft_stop(ctx, rhythm)


def _lesson_auto_finish_impl(loop, reason: str) -> None:
    from .lessons import Lesson
    loop.lessons.append(Lesson(kind=reason, trigger=reason,
                               rule="下次把任务拆小，或先补真实验收再跑",
                               evidence="自动收尾前撞了上限"))


RoundSupportMixin._lesson_auto_finish = _lesson_auto_finish


def _check_prebudget_impl(loop, prompt_estimate: int, max_out: int) -> None:
    """请求前预扣：DSH token-meter 式的准入，避免一次调用冲出预算。"""
    if loop.guard.tokens_used + prompt_estimate + max_out > loop.guard.per_task_tokens:
        raise BudgetExceeded(loop.guard.abort(
            "budget_exceeded", "预扣下一次请求会超出单任务预算，提前停止"))


def _check_prebudget(self, prompt_estimate: int, max_out: int) -> None:
    _check_prebudget_impl(self, prompt_estimate, max_out)

RoundSupportMixin._check_prebudget = _check_prebudget


def _plan_text(self, tool: str, args: dict) -> str:
    """执行前给用户看的一句话说明（有 intent 用 intent，没有就按动作兜底）。"""
    verbs = {"write_file": "写入", "apply_patch": "局部修改", "delete_file": "删除",
             "read_file": "读取", "list_files": "查看目录", "read_project": "浏览项目",
             "run_tests": "运行测试", "web_search": "联网搜索", "web_fetch": "抓取网页",
             "finish": "收尾"}
    target = (args.get("path") or args.get("file") or args.get("query")
              or args.get("command") or "")
    intent = str(args.get("intent") or "").strip()
    what = f"{verbs.get(tool, tool)} {target}".strip()
    return f"AI 说明：{intent}" if intent else f"AI 说明：准备{what}"


RoundSupportMixin._plan_text = _plan_text


def _trace_item(self, item: dict) -> None:
    from . import trace
    trace.record(self.root, getattr(getattr(self, "_current_task", None), "id", ""), item)


RoundSupportMixin._trace_item = _trace_item


def _project_note(self, task) -> str:
    from .project_map import prompt_note
    return prompt_note(self.workspace_for(task), getattr(task, "profile", "") or "code")


RoundSupportMixin._project_note = _project_note


def _allowed_text(self, allowed: list[str]) -> str:
    return "项目内除 tests/ 外" if "*" in allowed else ", ".join(allowed)


RoundSupportMixin._allowed_text = _allowed_text
