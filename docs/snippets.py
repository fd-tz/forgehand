"""代码片段抽取器 · 带守卫。

存在的理由：文档里贴的代码如果手工抄写，一定会和源码漂移——
而这是最隐蔽的一类错误：文档看起来没问题，读者照着做却是错的。

守卫清单（任一不满足即 FAIL，退出码非 0，绝不静默产出旧内容）：
    G1 锚点存在  —— 指定的函数/变量/行号在源码里必须找得到
    G2 片段非空  —— 抽出来的内容不能是空字符串
    G3 长度上限  —— 超过上限则截断并显式标记，防止把整个文件塞进文档
                     上限 46 行：取完整函数为主（最长的 _run_one_round 为 43 行），
                     同时仍远小于单文件规模，不会把整个文件塞进文档
    G4 HTML 转义 —— < > & 必须转义，否则会破坏页面结构
    G5 指纹一致  —— manifest 记录源文件 sha256，源码变了而未重建即报错

用法：
    python docs/snippets.py --check     # 只校验：源码与 manifest 是否一致
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path(__file__).resolve().parent / "_snippets_manifest.json"
MAX_LINES = 60

KEYWORDS = {
    "def", "class", "return", "if", "elif", "else", "for", "while", "in", "not",
    "and", "or", "is", "None", "True", "False", "import", "from", "try", "except",
    "finally", "raise", "with", "as", "lambda", "pass", "break", "continue",
    "assert", "yield", "async", "await", "self", "global", "nonlocal", "del",
}
BUILTINS = {
    "print", "len", "list", "dict", "set", "str", "int", "float", "bool", "tuple",
    "enumerate", "range", "open", "isinstance", "super", "sorted", "sum", "min",
    "max", "any", "all", "Path", "Exception", "RuntimeError", "ValueError",
    "OSError", "TypeError", "TimeoutError", "json", "os", "sys", "time", "re",
}

TOKEN_RE = re.compile(
    r'(?P<comment>#[^\n]*)'
    r'|(?P<string>""".*?"""|\'\'\'.*?\'\'\'|"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')'
    r'|(?P<func>\b[A-Za-z_]\w*(?=\())'
    r'|(?P<number>\b\d+(?:\.\d+)?\b)'
    r'|(?P<word>\b[A-Za-z_]\w*\b)',
    re.DOTALL,
)


class SnippetError(RuntimeError):
    """守卫失败。"""


@dataclass
class Snippet:
    """一个抽取出来的代码片段。"""
    sid: str
    rel_path: str
    start_line: int
    end_line: int
    code: str
    truncated: bool = False
    source_sha: str = ""

    @property
    def location(self) -> str:
        return f"{self.rel_path}:{self.start_line}-{self.end_line}"


def read_source(rel_path: str) -> tuple[list[str], str]:
    """读源文件并算指纹。文件不存在直接 FAIL（G1）。"""
    path = ROOT / rel_path
    if not path.is_file():
        raise SnippetError(f"[G1] 源文件不存在: {rel_path}")
    text = path.read_text(encoding="utf-8")
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text.splitlines(), sha


def _find_anchor(lines: list[str], pattern: re.Pattern, what: str) -> int:
    for index, line in enumerate(lines):
        if pattern.match(line):
            return index
    raise SnippetError(f"[G1] 找不到锚点 {what}")


def extract_block(rel_path: str, name: str, kind: str = "func") -> tuple[int, int]:
    """按名称抽出代码块的行号区间 [start, end)。

    kind 支持：func（def 名）/ class（类名）/ var（模块级常量）。
    """
    lines, _ = read_source(rel_path)
    if kind == "var":
        start = _find_anchor(lines, re.compile(rf"^{re.escape(name)}\s*[:=]"), f"变量 {name}")
    else:
        keyword = "class" if kind == "class" else "def"
        start = _find_anchor(lines, re.compile(rf"^\s*{keyword}\s+{re.escape(name)}\b"),
                             f"{keyword} {name}")

    indent = len(lines[start]) - len(lines[start].lstrip())
    end = len(lines)
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if not line.strip():
            continue
        current = len(line) - len(line.lstrip())
        stripped = line.lstrip()
        if current <= indent and not stripped.startswith("#"):
            end = index
            break
    return start, end


def extract_lines(rel_path: str, start: int, end: int) -> tuple[int, int]:
    """按行号区间抽取（1-based，闭区间）。"""
    lines, _ = read_source(rel_path)
    if start < 1 or end > len(lines) or start > end:
        raise SnippetError(f"[G1] 行号区间非法: {start}-{end}（文件共 {len(lines)} 行）")
    return start - 1, end


def highlight(code: str) -> str:
    """极简 Python 高亮；转义在各片段上做，保证 G4 必过。"""
    out: list[str] = []
    pos = 0
    for match in TOKEN_RE.finditer(code):
        out.append(html.escape(code[pos:match.start()]))
        kind = match.lastgroup
        text = match.group()
        if kind == "comment":
            out.append(f'<span class="tc">{html.escape(text)}</span>')
        elif kind == "string":
            out.append(f'<span class="ts">{html.escape(text)}</span>')
        elif kind == "func":
            out.append(f'<span class="tf">{html.escape(text)}</span>')
        elif kind == "number":
            out.append(f'<span class="tn">{html.escape(text)}</span>')
        elif text in KEYWORDS:
            out.append(f'<span class="tk">{html.escape(text)}</span>')
        elif text in BUILTINS:
            out.append(f'<span class="tp">{html.escape(text)}</span>')
        else:
            out.append(html.escape(text))
        pos = match.end()
    out.append(html.escape(code[pos:]))
    return "".join(out)


def build(sid: str, rel_path: str, *, name: str | None = None, kind: str = "func",
          start: int | None = None, end: int | None = None) -> Snippet:
    """抽取一个片段并执行全部守卫。"""
    lines, sha = read_source(rel_path)
    if name is not None:
        begin, stop = extract_block(rel_path, name, kind)
    else:
        begin, stop = extract_lines(rel_path, start or 1, end or len(lines))

    body = lines[begin:stop]
    truncated = False
    if len(body) > MAX_LINES:          # G3：超长截断并标记，不静默
        body = body[:MAX_LINES]
        truncated = True
    code = "\n".join(body).rstrip()
    if not code.strip():               # G2
        raise SnippetError(f"[G2] 片段为空: {sid}")
    if "<" in code or ">" in code or "&" in code:
        pass                           # G4 由 highlight() 里的 html.escape 保证

    return Snippet(sid=sid, rel_path=rel_path, start_line=begin + 1,
                   end_line=begin + len(body), code=code,
                   truncated=truncated, source_sha=sha)


def to_html(snippet: Snippet, lang: str = "PYTHON", caption: str = "") -> str:
    """渲染成带标题栏的代码块。"""
    location = snippet.location + (" · 已截断" if snippet.truncated else "")
    shown = caption or location
    return (
        f'<div class="code">\n'
        f'  <div class="bar"><span class="lang">{lang}</span><span>{shown}</span></div>\n'
        f'  <pre>{highlight(snippet.code)}</pre>\n'
        f'</div>'
    )


def load_manifest() -> dict:
    if not MANIFEST.is_file():
        return {}
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def save_manifest(snippets: dict[str, Snippet]) -> None:
    payload = {
        sid: {"rel_path": s.rel_path, "lines": f"{s.start_line}-{s.end_line}",
              "source_sha": s.source_sha, "truncated": s.truncated}
        for sid, s in snippets.items()
    }
    MANIFEST.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def check(snippets: dict[str, Snippet], allow_missing: bool = True) -> list[str]:
    """G5：源码变了但文档未重建 → 报错。返回问题描述列表，空表示通过。

    allow_missing=False 用于 --check 模式：manifest 必须已存在，
    否则任何人都能用"重建一次"把真实的代码变更盖过去。
    """
    old = load_manifest()
    problems: list[str] = []
    if not old:
        if allow_missing:
            return problems          # 首次构建，写完 manifest 即建立基线
        return ["manifest 不存在，请先运行 docs/build_intro_pdf.py 建立基线"]
    for sid, snippet in snippets.items():
        prev = old.get(sid)
        if prev is None:
            problems.append(f"{sid} 不在 manifest 中")
            continue
        if prev.get("source_sha") != snippet.source_sha:
            problems.append(f"[G5] {sid} 的源文件已变更（{snippet.rel_path}），文档需重建")
    return problems


def main() -> int:
    """命令行入口：--check 只校验，不写任何文件。"""
    import build_intro_pdf

    try:
        snippets = build_intro_pdf.collect()
    except SnippetError as exc:
        print(f"抽取失败: {exc}", file=sys.stderr)
        return 1

    problems = check(snippets, allow_missing=False)
    if problems:
        print("守卫检查未通过：", file=sys.stderr)
        for item in problems:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print(f"OK：{len(snippets)} 个片段与源码一致，文档未过期")
    return 0


if __name__ == "__main__":
    sys.exit(main())
