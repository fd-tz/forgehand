"""验收失败分类：把"红了"变成"红在哪一类、下一步查什么"。

为什么单独做：
- 自动修复轮需要一份即便没有 traceback 也能用的病历（命令写错、模块缺失、
  超时都不带 Python 栈）；
- 分类只读文本、不猜业务，分类结果里必须带原始输出片段，避免误导模型。
"""
from __future__ import annotations

import re

CATEGORIES: list[tuple[str, str, str]] = [
    ("syntax", r"SyntaxError|IndentationError|TabError",
     "按报错行修正语法；先用 `python -m py_compile` 单文件确认"),
    ("missing_dependency", r"ModuleNotFoundError|No module named",
     "安装/声明依赖，或把 import 改成项目内已有模块"),
    ("import_error", r"ImportError|cannot import name",
     "检查导出名与循环导入；确认模块路径在 sys.path 里"),
    ("collection", r"no tests ran|file or directory not found|ERROR: file",
     "测试路径不对：用测试发现得到的目录，别手写 tests/"),
    ("assertion", r"AssertionError|E\s+assert|FAILED tests/",
     "按 expected / actual 改实现，不要改断言来迁就代码"),
    ("timeout", r"timed out|Timeout|超时",
     "缩小用例或加超时；先跑单文件定位慢在哪"),
    ("permission", r"PermissionError|Access is denied|拒绝访问",
     "换可写目录或调整文件权限；不要在项目目录里跑安装包"),
    ("command", r"not recognized|command not found|命令不存在|FAIL 命令",
     "验收命令本身写错了：换成本机存在的可执行文件"),
]


def classify(output: str) -> tuple[str, str, str]:
    """返回 (类别, 下一步建议, 定位 file:line 或空串)。"""
    text = str(output or "")
    for name, pattern, hint in CATEGORIES:
        if re.search(pattern, text):
            return name, hint, _location(text)
    return "unknown", "先看原始输出的第一段报错，再决定改实现还是改命令", _location(text)


def _location(text: str) -> str:
    match = re.search(r'File "([^"]+)", line (\d+)', text)
    if match:
        return f"{match.group(1)}:{match.group(2)}"
    match = re.search(r"(tests?/[\w./-]+\.py):(\d+)", text)
    if match:
        return f"{match.group(1)}:{match.group(2)}"
    return ""


def describe(output: str, limit: int = 800) -> str:
    """没有 traceback 也能用的短病历；内容全是事实，不加评价。"""
    category, hint, where = classify(output)
    body = str(output or "").strip()
    if not body:
        return ""
    lines = [
        "## 失败分类",
        f"- 类型: {category}",
        f"- 定位: {where or '（输出里没有 file:line）'}",
        f"- 下一步: {hint}",
        "- 原始输出:",
        body[-limit:],
    ]
    return "\n".join(lines)
