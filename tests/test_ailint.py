"""AI 垃圾代码检测测试。

存在理由（实测结论，很关键）：
    对 `del cells; cells = {}` 这种"为消告警而写的垃圾"，
    ruff 即使用 --select ALL 也报不出来（ruff 0.17.3）。
    所以这些反模式必须有自己的检测，否则会一直留到有人手动读代码。
"""

from src.core import ailint


def write(tmp_path, name, code):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(code, encoding="utf-8")
    return path


def codes(findings):
    return [f.code for f in findings]


def test_catches_del_then_assign(tmp_path):
    """ruff --select ALL 都抓不到的那个反模式，这里必须抓到。"""
    write(tmp_path, "bad.py", '''
def render(game):
    cells = {p: "." for p in ()}
    for x in range(3):
        if x:
            pass
        else:
            del cells
            cells = {}
    return ""
''')
    findings = ailint.check_dir(tmp_path)
    assert "AI001" in codes(findings), "没抓到 del-then-assign"


def test_catches_silent_except_pass(tmp_path):
    """except Exception: pass 静默吞错 —— E722 只管裸 except，管不到这个。"""
    write(tmp_path, "bad.py", '''
def f():
    try:
        return 1
    except Exception:
        pass
''')
    assert "AI002" in codes(ailint.check_dir(tmp_path))


def test_catches_empty_comprehension(tmp_path):
    """`{p: v for p in ()}` 迭代源是空常量，结果恒为空。"""
    write(tmp_path, "bad.py", "cells = {p: 'x' for p in ()}\n")
    assert "AI003" in codes(ailint.check_dir(tmp_path))


def test_catches_self_assignment(tmp_path):
    write(tmp_path, "bad.py", "def f():\n    z = 1\n    z = z\n    return z\n")
    assert "AI004" in codes(ailint.check_dir(tmp_path))


def test_clean_code_passes(tmp_path):
    """正常代码不能误报 —— 否则任务会永远验收失败。"""
    write(tmp_path, "good.py", '''
def add(a, b):
    """相加。"""
    return a + b


def main():
    try:
        print(add(1, 2))
    except ValueError as exc:
        print(f"出错: {exc}")
''')
    assert ailint.check_dir(tmp_path) == []


def test_syntax_error_ignored(tmp_path):
    """语法错误交给 pytest / ruff 报，这里不重复报错。"""
    write(tmp_path, "broken.py", "def f(:\n")
    assert ailint.check_dir(tmp_path) == []


def test_skips_cache_dirs(tmp_path):
    (tmp_path / "__pycache__").mkdir()
    write(tmp_path, "__pycache__/junk.py", "x = 1\nx = x\n")
    assert ailint.check_dir(tmp_path) == []


def test_report_lists_every_finding(tmp_path):
    write(tmp_path, "bad.py", "def f():\n    z = 1\n    z = z\n")
    report = ailint.report(ailint.check_dir(tmp_path))
    assert "AI004" in report and "发现 1 处" in report


def test_report_clean_message():
    assert "未发现问题" in ailint.report([])


def test_works_when_workspace_path_contains_skip_name(tmp_path):
    """回归：工作区路径本身含 .worktrees 时，检查不能静默失效。

    真实事故：用绝对路径的 parts 判断跳过目录，而工作区就叫
    ./.worktrees/task-001 —— 于是每个文件都被跳过，还报告"未发现问题"。
    这种静默失效比误报危险得多。
    """
    ws = tmp_path / ".worktrees" / "task-001"
    write(ws, "src/snake.py", "def f():\n    z = 1\n    z = z\n    return z\n")
    findings = ailint.check_dir(ws)
    assert findings, "工作区路径含 .worktrees 时检查被静默跳过了"
    assert "AI004" in codes(findings)


def test_still_skips_cache_inside_workspace(tmp_path):
    """修完上面的问题后，依然要跳过工作区内部的 __pycache__。"""
    ws = tmp_path / ".worktrees" / "task-001"
    write(ws, "__pycache__/junk.py", "x = 1\nx = x\n")
    assert ailint.check_dir(ws) == []


# ---------------- CHG-17：test_quality 静态检查 ----------------

def test_rejects_constant_assert_in_tests(tmp_path):
    """禁恒真断言：assert True 永远通过，等于没测。"""
    write(tmp_path, "tests/test_x.py", "def test_a():\n    assert True\n")
    findings = ailint.check_dir(tmp_path)
    assert "AI005" in codes(findings)


def test_flags_test_without_any_assertion(tmp_path):
    write(tmp_path, "tests/test_x.py", "def test_a():\n    result = 1 + 1\n")
    findings = ailint.check_dir(tmp_path)
    assert "AI006" in codes(findings)


def test_pytest_raises_counts_as_assertion(tmp_path):
    write(tmp_path, "tests/test_x.py",
          "import pytest\n\ndef test_a():\n    with pytest.raises(ValueError):\n"
          "        int('x')\n")
    assert "AI006" not in codes(ailint.check_dir(tmp_path))


def test_test_quality_only_applies_to_tests_dir(tmp_path):
    """业务代码里的 assert 是契约检查，不该按测试质量规则报。"""
    write(tmp_path, "src/a.py", "def f():\n    assert True\n")
    assert "AI005" not in codes(ailint.check_dir(tmp_path))
