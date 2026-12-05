"""AI 垃圾代码检测：抓 ruff 抓不到的那类。

为什么需要它 —— 实测结论很重要：
    对 `del cells; cells = {}` 这种"为了消掉未使用告警而写的垃圾"，
    ruff 即使用 `--select ALL` 也报不出来（ruff 0.17.3 实测）。
    原因是 `del x` 在静态分析里算一次"使用"，于是赋值不再算未使用。

所以这里用 ast 直接抓四种反模式。它们的共同点是：
    **代码能跑、测试能过，但每一行都没有意义。**

反模式清单：
    1. del-then-assign：`del x` 之后又 `x = ...` —— 纯粹为了让变量"被用过"
    2. 占位赋值：`_ = x` / `x = x` 之类无意义的自我赋值
    3. 静默吞异常：`except Exception: pass`（裸 except 有 E722，这个没有）
    4. 空推导式：`{p: v for p in ()}` —— 迭代源是空常量，结果恒为空
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Finding:
    """一条问题。"""
    path: str
    line: int
    code: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line} [{self.code}] {self.message}"


# 静默吞异常的豁免：有些 except 里写 pass 是有意的（比如 cleanup），
# 但那也该写注释说明。这里只报完全没注释的裸 pass —— 保守起见仍报，
# 因为 AI 写这个是"为了让错误消失"，不是"有意忽略"。
def check_file(path: Path, rel: str = "") -> list[Finding]:
    """检查单个文件。"""
    rel = rel or path.name
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        # 语法错误不该在这里报 —— 那是 pytest / ruff 的事，不重复报错
        return []

    findings: list[Finding] = []
    findings += _check_del_then_assign(tree, rel)
    findings += _check_silent_except(tree, rel)
    findings += _check_empty_comprehension(tree, rel)
    findings += _check_self_assignment(tree, rel)
    findings += _check_test_quality(tree, rel)
    return findings


def _check_test_quality(tree: ast.AST, rel: str) -> list[Finding]:
    """测试质量（CHG-17 的 test_quality）：禁恒真断言、禁空测试。

    为什么用 AST 而不是写进 tester.md：强规则靠代码强制才稳 ——
    "禁止 assert True"这种话写在提示里，模型看一眼就忘；写成 linter
    失败信息，它必须改到通过为止。

    只检查 tests/ 下的文件：业务代码里的 assert 是契约检查，不是测试。
    `pytest.raises` 或任何 assert 都算"有断言"；两个都没有的 test_*
    函数多半是占位空壳。
    """
    if "tests" not in Path(rel.replace("\\", "/")).parts:
        return []
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert) and isinstance(node.test, ast.Constant):
            findings.append(Finding(
                rel, node.lineno, "AI005",
                "断言的是常量（assert True / assert False 之类），永远成立或永远失败 —— "
                "请断言具体的输出值",
            ))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.name.startswith("test_"):
            continue
        has_assert = any(isinstance(item, ast.Assert) for item in ast.walk(node))
        has_raises = any(
            isinstance(item, ast.Call) and _call_name(item).endswith("raises")
            for item in ast.walk(node))
        if not has_assert and not has_raises:
            findings.append(Finding(
                rel, node.lineno, "AI006",
                f"测试 {node.name} 没有任何断言，也没有 pytest.raises —— "
                f"它只能证明「没崩」，不能证明「对」",
            ))
    return findings


def _call_name(call: ast.Call) -> str:
    """取调用的点号名字（pytest.raises → pytest.raises），用于判断。"""
    func = call.func
    parts: list[str] = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return ".".join(reversed(parts))


def _check_del_then_assign(tree: ast.AST, rel: str) -> list[Finding]:
    """反模式一：`del x` 之后又给 x 赋值 —— 为了让变量显得"被用过"。"""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.Module, ast.For, ast.While, ast.If)):
            continue
        body = getattr(node, "body", []) + getattr(node, "orelse", [])
        deleted: dict[str, int] = {}
        for stmt in body:
            if isinstance(stmt, ast.Delete):
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        deleted[target.id] = stmt.lineno
                continue
            # del 之后又赋值 = 消告警的垃圾
            for name in _assigned_names(stmt):
                if name in deleted:
                    findings.append(Finding(
                        rel, stmt.lineno, "AI001",
                        f"`del {name}`（第 {deleted[name]} 行）之后又给 {name} 赋值 —— "
                        f"这是为了消掉未使用告警而写的死代码，直接删掉这个变量",
                    ))
    return findings


def _assigned_names(stmt: ast.stmt) -> list[str]:
    """取出一条语句里被赋值的变量名。"""
    names: list[str] = []
    targets: list[ast.expr] = []
    if isinstance(stmt, ast.Assign):
        targets = list(stmt.targets)
    elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
        targets = [stmt.target]
    for target in targets:
        for sub in ast.walk(target):
            if isinstance(sub, ast.Name):
                names.append(sub.id)
    return names


def _check_silent_except(tree: ast.AST, rel: str) -> list[Finding]:
    """反模式三：except 里只有 pass —— 错误被静默吞掉。"""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        body = [s for s in node.body if not isinstance(s, ast.Pass)]
        if body:
            continue        # 有实际处理逻辑，不报
        handler = node.type
        name = ast.unparse(handler) if handler is not None else "裸 except"
        findings.append(Finding(
            rel, node.lineno, "AI002",
            f"`except {name}:` 里只有 pass —— 错误被静默吞掉，"
            f"请至少记录日志或改成具体的异常类型",
        ))
    return findings


def _check_empty_comprehension(tree: ast.AST, rel: str) -> list[Finding]:
    """反模式四：推导式的迭代源是空常量，结果恒为空。"""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.ListComp, ast.DictComp, ast.SetComp,
                                 ast.GeneratorExp)):
            continue
        for gen in node.generators:
            it = gen.iter
            is_empty = (
                (isinstance(it, ast.Tuple) and not it.elts)
                or (isinstance(it, ast.List) and not it.elts)
                or (isinstance(it, ast.Dict) and not it.keys)
                or (isinstance(it, ast.Constant) and it.value in ("", None))
            )
            if is_empty:
                findings.append(Finding(
                    rel, node.lineno, "AI003",
                    "推导式的迭代源是空常量，结果永远是空 —— 这行没有意义，删掉",
                ))
    return findings


def _check_self_assignment(tree: ast.AST, rel: str) -> list[Finding]:
    """反模式二：`x = x` 自我赋值。"""
    findings: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and isinstance(node.value, ast.Name):
            if target.id == node.value.id:
                findings.append(Finding(
                    rel, node.lineno, "AI004",
                    f"`{target.id} = {target.id}` 自我赋值，删掉",
                ))
    return findings


def check_dir(root: Path) -> list[Finding]:
    """检查目录下所有 .py 文件（跳过缓存与虚拟环境）。"""
    skip = {".git", "__pycache__", ".venv", "venv", "node_modules",
            ".agent_cache", ".worktrees"}
    findings: list[Finding] = []
    for path in sorted(root.rglob("*.py")):
        # 只看相对于 root 的部分。用绝对路径判断会让检查静默失效 ——
        # 工作区本身就叫 ./.worktrees/task-001，绝对路径里必然含 ".worktrees"，
        # 于是所有文件都被跳过，还报告"未发现问题"。这种静默失效最危险。
        try:
            rel_parts = path.relative_to(root).parts
        except ValueError:
            continue
        if any(part in skip for part in rel_parts):
            continue
        rel = str(path.relative_to(root))
        findings += check_file(path, rel)
    return findings


def report(findings: list[Finding]) -> str:
    """格式化输出。"""
    if not findings:
        return "AI 垃圾代码检查: 未发现问题"
    lines = [f"AI 垃圾代码检查: 发现 {len(findings)} 处", ""]
    lines += [f"  {f}" for f in findings]
    return "\n".join(lines)
