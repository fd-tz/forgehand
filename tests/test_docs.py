"""文档守卫测试。

把 snippets.py 的守卫接进 pytest：源码一改（改名、删函数、换签名），
这里立刻红，而不是等读者照着过期文档做错事才发现。
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "docs"))

import build_intro_pdf  # noqa: E402
from snippets import SnippetError, build, check, highlight  # noqa: E402


def test_all_chapter_snippets_extract():
    """全部片段都能抽到、非空、且未被截断（截断说明片段选得太大）。"""
    snippets = build_intro_pdf.collect()
    assert snippets, "章节清单为空"
    for sid, snippet in snippets.items():
        assert snippet.code.strip(), f"{sid} 抽出来是空的（G2）"
        assert not snippet.truncated, f"{sid} 被截断，请缩小片段范围（G3）"


def test_key_snippets_keep_expected_anchor():
    """关键片段必须仍含它要证明的那行代码 —— 防"代码变了但文档没跟着变"。"""
    cases = {
        "sandbox_resolve": "def resolve_path",
        "tools_perm": "WRITE_PERMISSION",
        "tools_check": "无权写入",
        "cache_key": "deps_fingerprint",
        "guard_call": "max_billed_calls",
        "tasks_trans": '"done": set()',
        "web_search": "billed",
    }
    for sid, anchor in cases.items():
        path, kwargs = _locate(sid)
        snippet = build(sid, path, **kwargs)
        assert anchor in snippet.code, f"{sid} 里找不到 {anchor!r}，文档已与源码脱节"


def test_manifest_matches_current_source():
    """G5：manifest 记录的指纹必须与当前源码一致，否则文档需重建。"""
    problems = check(build_intro_pdf.collect(), allow_missing=False)
    assert problems == [], f"文档已过期，请运行 python docs/build_intro_pdf.py：{problems}"


def test_missing_anchor_fails_loudly():
    """G1：锚点不存在必须报错，不能静默产出空片段。"""
    with pytest.raises(SnippetError, match="找不到锚点"):
        build("ghost", "src/core/tools.py", name="definitely_not_a_function")


def test_highlight_escapes_html():
    """G4：比较运算符等必须转义，否则会破坏页面结构。"""
    out = highlight("if a < b and c > d:")
    assert "&lt;" in out and "&gt;" in out
    assert "<b" not in out


def test_line_range_out_of_bounds_fails():
    """行号越界要报错，而不是抽出半截代码。"""
    with pytest.raises(SnippetError, match="行号区间非法"):
        build("bad_range", "src/core/tools.py", start=1, end=99999)


def _locate(sid: str):
    """按片段 ID 反查它在章节清单里的位置。"""
    for chapter in build_intro_pdf.CHAPTERS:
        for item_sid, rel_path, kwargs, _caption in chapter["items"]:
            if item_sid == sid:
                return rel_path, kwargs
    raise AssertionError(f"{sid} 不在章节清单中")


def count_test_functions() -> int:
    """用 ast 统计测试函数数量（不真跑 pytest，快且不依赖插件）。"""
    import ast

    total = 0
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        total += sum(
            1 for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")
        )
    return total


def test_docs_numbers_match_reality():
    """README / 素材清单里的关键数字不能漂移。

    为什么单独加这条：G1–G5 只守 PDF 里的代码片段，管不到正文里的数字。
    而数字恰恰最容易过期 —— 开发时就漏过两次（改了片段上限没同步说明、
    测试数涨了没同步清单）。文档里写着"用代码强制约束"，那这条缺口就该自己补上。
    """
    import snippets

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    checklist = (ROOT / "docs" / "素材清单.md").read_text(encoding="utf-8")
    manifest = snippets.load_manifest()

    test_count = count_test_functions()
    assert test_count > 0, "没统计到测试函数，检查 tests/ 目录"
    assert f"{test_count} 项测试" in readme, f"README 未写明 {test_count} 项测试"
    assert f"**{test_count} 项测试**" in checklist, f"素材清单未写明 {test_count} 项测试"

    # 片段上限：文档里写的必须与代码里的常量一致
    assert f"超 {snippets.MAX_LINES} 行" in readme, (
        f"README 的 G3 上限与 snippets.MAX_LINES（{snippets.MAX_LINES}）不一致"
    )

    # 片段数与页数：从 manifest 与实际 PDF 读，不手写
    assert manifest, "manifest 为空，请先运行 docs/build_intro_pdf.py"
    assert f"{len(manifest)} 段代码" in checklist, (
        f"素材清单未写明 {len(manifest)} 段代码"
    )

    # 页数校验依赖 pypdf，而它只是"重建文档"用的可选工具，不是运行依赖。
    # 缺失时应跳过这一项，而不是让整条守卫失败 ——
    # 否则没装 pypdf 的人会看到一条与代码质量无关的红灯，久了就没人看测试了。
    pdf_path = build_intro_pdf.OUTPUT_PDF
    if pdf_path.is_file():
        try:
            from pypdf import PdfReader
        except ImportError:
            pytest.skip("未安装 pypdf，跳过 PDF 页数校验（pip install pypdf 可启用）")

        pages = len(PdfReader(str(pdf_path)).pages)
        assert f"{pages} 页项目介绍" in checklist, (
            f"素材清单的项目介绍页数与实际不符（实际 {pages} 页）"
        )


def test_plan_keeps_learned_items():
    """计划里"从 DeepSeek 吸取什么"不能被后续改文档时删掉。

    为什么单独守：这些是**决策记录**，不是普通说明文字。
    它们回答"为什么 P3 第一件事是 Prefix Caching"——
    半年后回来看，没有这段就只剩一个孤零零的任务名，
    不知道当初为什么这么排。
    """
    from pypdf import PdfReader

    try:
        text = "".join((page.extract_text() or "")
                       for page in PdfReader(build_intro_pdf.OUTPUT_PDF).pages)
    except Exception:  # PDF 不存在或读不出时退回检查正文源
        text = (ROOT / "docs" / "intro_body.html").read_text(encoding="utf-8")

    must_keep = [
        "Prefix Caching",      # 最值钱的那一刀
        "批量只读调用",
        "MLA",                 # 借鉴来源要说清
        "Job Object",          # Windows 完整沙箱的落点
        "单写者",              # 抄的时候别破的约束
        # 成本基线：这是**实测证据**，不是推测。
        # 它回答"为什么 P3 第一件事是观测而不是优化"——
        # 没了这组数字，后续优化的效果就无从判断。
        "5.5",                 # 单价差距倍数
        "0.113",               # 对方的 ¥/M
        "0.625",               # 我们的 ¥/M
        "cached_tokens",       # 观测手段
        "先观测",              # 顺序不能反
    ]
    # PDF 提取会往字与字之间插空格（字距调整被当成空格），
    # 直接 in 判断会假失败 —— 比对前先把空格全部抹掉。
    flat = "".join(text.split())
    missing = [item for item in must_keep
               if "".join(item.split()) not in flat]
    assert not missing, f"计划/吸取章节丢失了关键项: {missing}"


def test_pdf_prose_numbers_match_reality():
    """PDF 正文里的手写数字也必须和事实一致。

    为什么单独加这条：G1–G5 只守**代码片段**，管不到封面与表格里手写的数字。
    实际事故：代码已是 0.6.0 / 500000 / 146 项，PDF 仍印着 v0.1.0 / 50,000 / 71 项。
    读者照着做就是错的，而文档看着毫无问题。

    修法是构建时替换占位符（见 build_intro_pdf.substitute_facts），
    这条测试负责盯住"替换后的产物确实正确"。
    """
    import re

    html_path = build_intro_pdf.OUTPUT_HTML
    if not html_path.is_file():
        pytest.skip(f"尚未构建 HTML（{html_path}），跳过正文数字校验")

    text = html_path.read_text(encoding="utf-8")
    facts = build_intro_pdf.compute_facts()

    # 占位符不能残留
    left = re.findall(r"__[A-Z_]+__", text)
    assert not left, f"正文仍有未替换的占位符: {sorted(set(left))}"

    # 真值必须出现在正文里
    assert f"v{facts['VERSION']}" in text, f"正文版本号不是 {facts['VERSION']}"
    assert f"{facts['TEST_COUNT']} 项" in text, (
        f"正文测试数不是 {facts['TEST_COUNT']}")

    # 过期值不能出现：这几个是历史上真实漂移过的
    stale = ["v0.1.0", "50,000 /", " 71 项"]
    for bad in stale:
        assert bad not in text, f"正文里出现过期的数字 {bad}"


def test_pdf_file_contains_real_version():
    """最终 PDF 里必须是当前版本 —— 封面印错版本，整份文档的可信度都打折。"""
    pdf_path = build_intro_pdf.OUTPUT_PDF
    if not pdf_path.is_file():
        pytest.skip("PDF 未构建")
    try:
        from pypdf import PdfReader
    except ImportError:
        pytest.skip("未安装 pypdf，跳过")

    cover = (PdfReader(str(pdf_path)).pages[0].extract_text() or "").replace(" ", "")
    assert f"v{build_intro_pdf.compute_facts()['VERSION']}".replace(".", ".") in cover, (
        f"封面版本不是 v{build_intro_pdf.compute_facts()['VERSION']}"
    )
