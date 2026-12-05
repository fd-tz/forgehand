"""TDD：预期红与实现缺陷红要分开。

默认关闭（`rework.tdd`），因为顺序与「允许测试先失败」会改变验收语义。
开启后：
1. Tester 子任务先跑；Coder 依赖第一个 Tester；
2. Tester 的验收若只在断言上失败（测试写好、实现还没写），记为**预期红**并通过；
3. 语法 / 导入 / 测试路径错误仍判失败 —— 那不是预期红，是测试本身没写对。
"""
from __future__ import annotations

from . import failure


def enabled(cfg: dict) -> bool:
    return bool((cfg.get("rework") or {}).get("tdd", False))


def expected_red(role: str, output: str) -> bool:
    if str(role).lower() != "tester":
        return False
    category, _hint, _where = failure.classify(output)
    return category == "assertion"


def order_children(children: list) -> list:
    """Tester 排前面，并让 Coder 显式依赖第一个 Tester。"""
    testers = [c for c in children if str(getattr(c, "assignee", "")).lower() == "tester"]
    if not testers:
        return children
    for child in children:
        if str(getattr(child, "assignee", "")).lower() != "coder":
            continue
        if any(dep in {t.id for t in testers} for dep in (child.depends_on or [])):
            continue
        child.depends_on = list(child.depends_on or []) + [testers[0].id]
    priority = {"tester": 0, "coder": 1, "reviewer": 2}
    return sorted(children, key=lambda c: priority.get(
        str(getattr(c, "assignee", "")).lower(), 3))
