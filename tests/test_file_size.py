"""文件规模守卫。

为什么要用测试来守：
    单文件 400-800 行的约定，靠人记是靠不住的 —— 每次"就再加一个小功能"
    都会让文件涨一点，等发现超了已经是 880 行，拆起来很痛。
    而 loop.py 确实就是这样涨上去的，最后不得不单独开一张卡来拆。

    与其事后拆，不如超了就红。

上限为什么是 800：
    800 行在编辑器里大约需要滚动 6-8 屏，已经是一个改动时容易顾此失彼的规模。
    但个别模块天生就大（比如工具注册表），所以用 EXEMPT 显式登记豁免，
    而不是悄悄把上限调高 —— 豁免是"我知道它大且接受"，
    调上限则是让所有人都失去约束。
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

MAX_LINES = 800

# 显式豁免：这些文件天生就大，且内容是平铺的数据/分支，拆开反而更难读。
# 登记时要写清理由 —— 豁免不是"懒得拆"的遮羞布。
EXEMPT: dict[str, str] = {
    "src/core/tools.py": "工具注册表：schema 定义 + 若干平铺的工具实现，"
                         "拆开会让工具与其 schema 分离，反而更难维护",
    "src/harness/webui_page.py": "单页前端的 HTML/CSS/JS 全在一个字符串里；"
                                 "按行拆成多个常量只会让页面装配变复杂，"
                                 "且不涉及 Python 逻辑（静态资源，由测试锚点守卫）",
}


def _python_files() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_no_source_file_exceeds_limit():
    too_big = []
    for path in _python_files():
        rel = path.relative_to(ROOT).as_posix()
        if rel in EXEMPT:
            continue
        lines = len(path.read_text(encoding="utf-8").splitlines())
        if lines > MAX_LINES:
            too_big.append(f"{rel}: {lines} 行")
    assert not too_big, (
        f"以下文件超过 {MAX_LINES} 行，请拆分（或登记到 EXEMPT 并写明理由）：\n"
        + "\n".join(too_big))


def test_exempt_files_are_real():
    """豁免名单里的文件必须真的存在 —— 否则是改名后留下的僵尸条目。"""
    for rel in EXEMPT:
        assert (ROOT / rel).is_file(), f"豁免的文件不存在: {rel}"


def test_exempt_files_have_reason():
    assert all(reason.strip() for reason in EXEMPT.values())


def test_loop_is_under_limit():
    """loop.py 是被这个守卫逼着拆的那个文件，单独盯一下防止反弹。"""
    lines = len((SRC / "harness" / "loop.py").read_text(encoding="utf-8").splitlines())
    assert lines <= MAX_LINES, f"loop.py 又涨回 {lines} 行了"


def test_orchestration_moved_out_of_loop():
    """编排职责确实在 orchestrator 里，不是留在 loop 里假装拆过了。"""
    loop_text = (SRC / "harness" / "loop.py").read_text(encoding="utf-8")
    orch_text = (SRC / "harness" / "orchestrator.py").read_text(encoding="utf-8")
    assert "def run_pipeline" in orch_text
    assert "def run_pipeline" not in loop_text
    assert "def _run_review" in orch_text
    assert "OrchestratorMixin" in loop_text, "loop 必须继承 mixin，否则方法取不到"


@pytest.mark.parametrize("rel", [
    "src/harness/loop.py",
    "src/harness/orchestrator.py",
    "src/harness/verification.py",
    "src/harness/results.py",
])
def test_modules_import_cleanly(rel):
    """拆出来的模块必须能被独立导入 —— 循环导入会在这里暴露。"""
    import importlib

    module = rel.replace("src/", "src.").removesuffix(".py").replace("/", ".")
    assert importlib.import_module(module) is not None
