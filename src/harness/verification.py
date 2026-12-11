"""验收：命令 + 场景 lint + LLM-as-a-Judge。

从 loop.py 拆出来：验收关心的是"怎么判定这一轮算不算过"，
不是"怎么跟模型对话"。三种场景共用这条主干，只是插头不同：
    code     → pytest/ruff + ai-lint
    research → 无命令 + 文字 lint + 评审
    writing  → 无命令 + 文字 lint + 评审

拆成 mixin 而不是独立类：这些方法要用 self.cfg / self.guard /
self.profile / self.model_cfg，独立类得把整个 loop 传进去，
调用点（含测试）全都要改；mixin 保持零改动。
"""
from __future__ import annotations

from pathlib import Path

from ..core import ailint, holes, judge as judgemod, sandbox, textlint, throttle
from . import discovery, tdd, verify as verifymod
from .tasks import Task

# python -c 的回显白名单：只给退出码 / 断言结果 / 前几行，
# 不把任意文件全文灌回上下文。宽方案（保留 python -c + 回显过滤）
# 是 CHG-28 二选一里的落地项：收参数形状会动现有验收命令，
# 回显过滤则是零改动的收窄。
INLINE_MAX_LINES = 12
INLINE_MAX_CHARS = 800


def _filter_inline_output(text: str) -> str:
    """按白名单截断 python -c 的输出，并明确标注被截断。"""
    lines = (text or "").splitlines()
    kept = lines[:INLINE_MAX_LINES]
    body = "\n".join(kept)
    if len(body) > INLINE_MAX_CHARS:
        body = body[:INLINE_MAX_CHARS]
    clipped = len(lines) > INLINE_MAX_LINES or len("\n".join(lines)) > INLINE_MAX_CHARS
    if clipped:
        body += (f"\n…（python -c 输出按白名单截断：共 {len(lines)} 行；"
                 f"需要完整输出请写脚本落盘再读）")
    return body


class VerificationMixin:
    """验收相关能力。被 RalphLoop 继承，不单独实例化。"""

    def _verify(self, task: Task, workspace: Path | None = None) -> tuple[bool, str]:
        """按场景验收：命令 + 对应 lint + 可选 LLM 评审。

        没有命令也允许验收，前提是该场景声明了 llm_judge ——
        否则就是"没有验收标准"，不能默认放行。
        """
        ws = workspace or self.workspace
        acceptance = task.acceptance or {}
        commands = acceptance.get("commands", [])
        use_judge = (self.profile.verify_method == "llm_judge"
                     or bool(acceptance.get("judge")))
        if not commands and not use_judge:
            # 内容型 single 任务通常没有 pytest：有真实产出且声明了断言点，
            # 按完成收尾，但把“无自动验收”写进输出，避免假装跑过测试。
            if (getattr(task, "assignee", "") == "single"
                    and acceptance.get("assert_points")
                    and self._has_visible_output(ws)):
                return True, "该任务没有自动验收命令；检测到产出文件，按完成收尾（建议人工复核）"
            return False, "该任务没有配置验收命令，需人工确认"
        outputs: list[str] = []
        all_ok = True
        # 快的先跑（见 verify.order）：ruff 1 秒 vs pytest 几十秒。
        for command in verifymod.order(commands):
            command = verifymod.speed_up_pytest(command)
            ok, text = self._run_verify_command(command, ws)
            all_ok = all_ok and ok
            outputs.append(text)

        # 验收命令写错路径（tests/ vs src/tests）不该判"任务没做完"：
        # 只在"找不到测试/没收集到"这类错误上换标准命令重试一次。
        all_ok = self._rescue_verify(all_ok, ws, outputs)

        all_ok = self._quality_gate(all_ok, ws, outputs)
        linter = self.profile.linter
        if linter == "ai_lint":
            all_ok = self._ai_lint(ws, outputs) and all_ok
        elif linter == "repetition":
            all_ok = self._text_lint(ws, outputs) and all_ok

        # TDD：Tester 的断言红是"测试先写、实现未写"的预期红，不是失败；
        # 语法/导入/路径错误仍算失败（测试本身没写好）。
        if (not all_ok and tdd.enabled(self.cfg)
                and tdd.expected_red(getattr(self.last_ctx, "role", ""),
                                     "\n".join(outputs))):
            outputs.append("[TDD] 预期红：测试已写入，断言未通过，等待实现")
            return True, "\n\n".join(outputs)

        # 评委放在最后：前面的确定性检查已经挂了就别再花一次调用钱。
        if use_judge and all_ok:
            all_ok = self._judge(task, ws, outputs) and all_ok
        return all_ok, "\n\n".join(outputs)

    def _has_visible_output(self, ws: Path) -> bool:
        try:
            for item in Path(ws).rglob("*"):
                if item.is_file() and not item.name.startswith(".") and item.name != "prompt.md":
                    rel = item.relative_to(ws).as_posix()
                    if not rel.startswith((".harness/", ".agent_logs/", ".agent_cache/", ".worktrees/", ".pytest_cache/", "node_modules/", "__pycache__/")):
                        return True
        except OSError:
            return False
        return False

    def _rescue_verify(self, all_ok: bool, ws: Path, outputs: list[str]) -> bool:
        if all_ok:
            return True
        rescued, note = self._verify_fallback(ws, outputs)
        if rescued:
            outputs.append(note)
            return True
        smoke, note = self._artifact_smoke(ws, "\n".join(outputs))
        if smoke:
            outputs.append(note)
            return True
        return False

    def _artifact_smoke(self, ws: Path, output: str) -> tuple[bool, str]:
        """没有测试时，绿不了就别硬等：HTML 产物存在且能加载脚本就按冒烟过。"""
        text = output.lower()
        no_tests = ("no tests ran" in text or "rc=5" in text
                    or "file or directory not found" in text
                    or "error: file or directory" in text)
        if not no_tests:
            return False, ""
        index = ws / "index.html"
        if index.is_file():
            html = index.read_text(encoding="utf-8", errors="replace").lower()
            if "<script" in html and (ws / "js").is_dir():
                return True, "[SMOKE] 无 pytest 用例；index.html + js/ 已存在，按页面冒烟验收"
        return False, ""

    def _quality_gate(self, all_ok: bool, ws: Path, outputs: list[str]) -> bool:
        if all_ok and self._weak_pytest(ws):
            outputs.append("[QUALITY] 验收测试没有引用项目产物（只是环境探针），"
                           "不能算完成；请补真实断言")
            return False
        return all_ok

    def _weak_pytest(self, ws: Path) -> bool:
        """pytest 通过但所有测试都是环境探针 → 不算验收。

        真实事故：模型写了 tests/test_env_probe.py（只 assert node 存在），
        pytest 绿了，任务被导出成"作品"，但页面/JS 一行没被断言。
        """
        tests = [p for p in (ws / "tests").rglob("test_*.py")] if (ws / "tests").is_dir() else []
        if not tests:
            return False
        sources = [p for p in ws.rglob("*")
                   if p.is_file() and p.suffix in (".py", ".js", ".html", ".css")
                   and "tests" not in p.relative_to(ws).parts
                   and not any(x in p.relative_to(ws).parts
                               for x in (".harness", ".agent_cache", ".pytest_cache"))]
        if not sources:
            return False
        tokens: set[str] = set()
        for src in sources[:50]:
            rel = src.relative_to(ws).as_posix()
            tokens.add(rel)
            tokens.add(src.name)
            tokens.add(src.stem)
        for test in tests:
            try:
                text = test.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(token and token in text for token in tokens):
                return False
        return True

    def _verify_fallback(self, ws: Path, outputs: list[str]) -> tuple[bool, str]:
        """验收命令的路径/收集错误：换 python -m pytest（必要时加目录）再试。

        只在 collection 类错误上兜底，断言失败绝不放过 ——
        那不是命令写错，是代码真的没过。
        """
        text = "\n".join(outputs).lower()
        hints = ("file or directory not found", "no tests ran",
                 "error: file or directory", "unrecognized arguments",
                 "no module named pytest")
        if not any(h in text for h in hints):
            return False, ""
        commands = []
        found = discovery.discover_test_command(ws)
        if found:
            commands.append(found)
        commands.append("python -m pytest -q")
        for rel in ("tests", "src/tests", "test"):
            if (Path(ws) / rel).is_dir():
                commands.append(f"python -m pytest {rel} -q")
        if "no module named pytest" in text:
            commands.append("python -m unittest discover -q")
        for command in commands:
            ok, out = self._run_verify_command(command, ws)
            outputs.append(f"[fallback] {out}")
            if ok:
                return True, f"[fallback] 验收命令路径修正为: {command}"
        return False, ""

    def _verify_after_abort(self, task, ws) -> tuple[bool, str]:
        """止损/断网后先验一遍：活干完了就按完成收尾，别让用户手动续跑。"""
        if not ((task.acceptance or {}).get("commands") or []):
            return False, ""
        try:
            return self._verify(task, ws)
        except Exception:      # noqa: BLE001 —— 验收失败就是没过
            return False, ""

    def _run_verify_command(self, command: str, ws: Path) -> tuple[bool, str]:
        """跑一条验收命令。拆出来是为了让 _verify 保持在可展示的篇幅内。

        命令不存在 / 平台不支持属于**验收失败**，不是 harness 崩溃：
        原实现让 SandboxError 直接冒泡，一条写错可执行文件名的验收命令
        就会把整轮按 `llm_error` 止损，白烧掉所有 token。这里转成
        带 FAIL 标记的输出回给模型，它才有机会自己改正命令。

        两个固定小洞在这里过一遍（CHG-27/28）：
        ENV_PREFIX —— 前缀只转 env，剥完后 argv[0] 仍查固定命令表；
        PY_INLINE  —— python -c 保留，但回显按白名单截断。
        """
        cfg = self.cfg.get("holes") or {}
        try:
            env, parts = verifymod.split_env(command)
        except ValueError as exc:
            return False, f"$ {command}\n[FAIL 命令无法解析: {exc}]"
        if not parts:
            return False, f"$ {command}\n[FAIL 命令为空（只给了环境变量前缀）]"
        if env:
            problem_env = self._hole_error(holes.ENV_PREFIX, cfg, command)
            if problem_env:
                return False, problem_env
        problem = verifymod.check_program(parts, had_env=bool(env))
        if problem:
            return False, f"$ {command}\n[FAIL {problem}]"
        problem_py = verifymod.check_python_args(parts)
        if problem_py:
            return False, f"$ {command}\n[FAIL {problem_py}]"
        inline = verifymod.is_inline_python(parts)
        if inline:
            problem_inline = self._hole_error(holes.PY_INLINE, cfg, command)
            if problem_inline:
                return False, problem_inline
        try:
            result = sandbox.run_command(
                parts, cwd=ws,
                cpu_seconds=int(self.cfg["sandbox"]["cpu_seconds"]),
                memory_mb=int(self.cfg["sandbox"]["memory_mb"]),
                max_processes=int(self.cfg["sandbox"]["max_processes"]),
                timeout=int(self.cfg["sandbox"]["timeout_seconds"]),
                env=env,
            )
        except sandbox.SandboxError as exc:
            return False, f"$ {command}\n[FAIL {exc}]"
        ok = result.returncode == 0 and not result.timeout
        body = (f"{(result.stdout or '')[:1200]}\n{(result.stderr or '')[:600]}")
        if inline:
            body = _filter_inline_output(body)
        return ok, (f"$ {command}\n[{'OK' if ok else 'FAIL'} rc={result.returncode}]\n"
                    f"{body}")

    def _hole_error(self, hole_id: str, cfg: dict, command: str) -> str:
        """验收命令用的洞也要过同一张表（关闭 / 组合未登记都拒绝）。"""
        reason = holes.require(getattr(self, "_hole_state", None), hole_id, cfg)
        if not reason:
            return ""
        return f"$ {command}\n[FAIL {reason}；请换一种写法再验收]"

    def _ai_lint(self, ws: Path, outputs: list[str]) -> bool:
        """AI 垃圾代码检查：内置，不依赖用户配置。"""
        if not self.cfg.get("lint", {}).get("ai_check", True):
            return True
        findings = ailint.check_dir(ws)
        outputs.append(f"$ forgehand:ai-lint\n"
                       f"[{'OK' if not findings else 'FAIL'} {len(findings)} 处]\n"
                       f"{ailint.report(findings)}")
        return not findings

    def _text_lint(self, ws: Path, outputs: list[str]) -> bool:
        """文字垃圾检查：车轱辘话 + 套话密度。只在文字场景跑。"""
        if not self.cfg.get("lint", {}).get("text_check", True):
            return True
        findings = textlint.check_dir(ws)
        outputs.append(f"$ forgehand:text-lint\n"
                       f"[{'OK' if not findings else 'FAIL'} {len(findings)} 处]\n"
                       f"{textlint.report(findings)}")
        return not findings

    def _judge(self, task: Task, ws: Path, outputs: list[str]) -> bool:
        """LLM-as-a-Judge：读任务要求 + 文档，给分并做阈值判定。"""
        cfg = self.cfg.get("judge", {}) or {}
        if not cfg.get("enabled", True):
            outputs.append("$ forgehand:judge\n[FAIL] 评审未启用（judge.enabled=false）")
            return False
        min_score = float(cfg.get("min_score", judgemod.DEFAULT_MIN_SCORE))
        docs = judgemod.collect_documents(
            ws, int(cfg.get("max_chars", judgemod.DEFAULT_MAX_CHARS)))
        # 评审也是一次模型调用，同样要节流，避免和主循环一起打满限流。
        throttle.wait_before_call(
            min_interval=float(self.cfg.get("model", {}).get(
                "min_call_interval", throttle.DEFAULT_MIN_INTERVAL)),
            had_failure=throttle.consecutive_failures() > 0)
        result = judgemod.judge_documents(
            task.title,
            list(task.acceptance.get("assert_points", []) or []),
            docs,
            api_key=self.api_key,
            model=self.model_cfg["model"],
            base_url=self.model_cfg["base_url"],
            timeout=int(self.model_cfg.get("timeout_seconds", 120)),
            min_score=min_score,
            max_tokens=int(cfg.get("max_output_tokens", 3000)),
        )
        if result.total_tokens:
            self.guard.consume_tokens(
                result.total_tokens, task.id,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                cached_tokens=result.cached_tokens)
        outputs.append("$ forgehand:judge\n" + result.report(min_score))
        self.logger.info("judge", f"score={result.score:.2f} ok={result.ok}",
                         task_id=task.id, role="Judge")
        return result.ok
