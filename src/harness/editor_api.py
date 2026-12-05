"""编辑器侧接口：本地诊断 / 幽灵补全 / 解释与修复建议。

为什么单独成模块：
- 补全与修复都**人工触发**，不进 Ralph 循环、不占 12 组、不写 tool_call 埋点；
  和"任务执行"是两条完全不同的调用路径，混在 webui.py 里容易越写越乱。
- 补全有硬上限（96 token / 2K 上下文），修复有 900 token 上限，
  这些常量集中在这里，改的时候只改一处。
"""
from __future__ import annotations

import ast
from typing import Any

from ..core import config as cfgmod
from ..core import holes, llm

COMPLETE_MAX_TOKENS = 96
COMPLETE_CONTEXT = 2000
ASSIST_MAX_TOKENS = 1200
ASSIST_CODE_LIMIT = 12000


def check_python(rel: str, content: str) -> dict[str, Any]:
    """本地语法诊断（毫秒级，不走模型、不花 Key）。"""
    if not rel.endswith(".py"):
        return {"ok": True}
    try:
        ast.parse(content)
        return {"ok": True}
    except (SyntaxError, ValueError) as exc:
        return {"ok": False, "line": getattr(exc, "lineno", 0),
                "message": getattr(exc, "msg", str(exc))}


def api_key() -> str:
    try:
        return cfgmod.get_api_key()
    except Exception as exc:
        raise ValueError(f"还没配置 API Key：{exc}") from exc


def completion_enabled(config: dict[str, Any]) -> bool:
    return holes.enabled(holes.INLINE_COMPLETION, config.get("holes") or {})


def complete(config: dict[str, Any], prefix: str, suffix: str = "",
             path: str = "") -> dict[str, Any]:
    """幽灵补全：停顿后请求一次，只回插入文本。"""
    if not completion_enabled(config):
        raise ValueError("补全已在 config.holes.INLINE_COMPLETION 关闭")
    key = api_key()
    before = str(prefix or "")[-COMPLETE_CONTEXT:]
    after = str(suffix or "")[:400]
    prompt = (
        "你在做代码补全。只输出接下来要插入的代码片段，"
        "不要解释、不要 markdown 围栏、不要重复已有内容。\n"
        f"文件: {path or '(未命名)'}\n--- 光标前 ---\n{before}\n"
        f"--- 光标后 ---\n{after}")
    base_url = config["model"]["base_url"]
    model = config["model"].get("completion_model") or (
        "deepseek-chat" if "deepseek" in str(base_url) else
        config["model"]["model"])
    try:
        result = _chat(config, prompt, key, model, COMPLETE_MAX_TOKENS)
    except Exception:
        # 自定义 base_url 不一定有 deepseek-chat：退回主模型再试一次。
        result = _chat(config, prompt, key, config["model"]["model"],
                       COMPLETE_MAX_TOKENS)
    text = (result.content or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text.split("\n", 1)[1] if "\n" in text else ""
    return {"text": text.strip("\n"), "tokens": result.total_tokens}


def _chat(config: dict[str, Any], messages, key: str, model: str,
          max_tokens: int):
    if isinstance(messages, str):
        messages = [{"role": "user", "content": messages}]
    return llm.chat(
        messages,
        api_key=key,
        model=model,
        base_url=config["model"]["base_url"],
        timeout=int(config["model"].get("timeout_seconds", 120)),
        max_tokens=max_tokens, max_retries=1, tools=None,
    )


def _parse_edits(text: str) -> list[dict[str, str]]:
    """从模型回复里取 edits；只接受 old/new 都在、且 old 非空的结构。"""
    import json
    import re

    blob = ""
    fenced = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text or "")
    if fenced:
        blob = fenced.group(1)
    else:
        start, end = (text or "").find("{"), (text or "").rfind("}")
        if start >= 0 and end > start:
            blob = text[start:end + 1]
    if not blob:
        return []
    try:
        data = json.loads(blob)
    except (ValueError, TypeError):
        return []
    edits = []
    for item in (data.get("edits") or [])[:20]:
        if not isinstance(item, dict):
            continue
        old, new = str(item.get("old") or ""), str(item.get("new") or "")
        if old and old != new:
            edits.append({"old": old, "new": new})
    return edits


def assist(config: dict[str, Any], mode: str, code: str, path: str = "",
           diagnostics: str = "", line: int = 0) -> dict[str, Any]:
    """解释 / 修复建议：人工点一次才调用，不挂在保存钩子上。

    fix 返回**结构化 edits**（old/new），由前端在原文里定点替换 ——
    不整文件覆盖，也不会把没让改的行冲掉。
    """
    mode = "fix" if str(mode).lower() == "fix" else "explain"
    key = api_key()
    if mode == "fix":
        ask = ("针对下面的诊断错误给出**最小修改**（不要重写整个文件）。"
               "只输出 JSON，不要额外解释，格式："
               '{"note":"一句话原因",'
               '"edits":[{"old":"要替换的原文（含缩进，与文件完全一致，'
               '尽量短但唯一）","new":"替换后的文本"}]}')
    else:
        ask = "解释下面这段代码在做什么、哪里可能出错、给出下一步。"
    from . import code_context

    snippet, start, end = code_context.extract(str(code), line, ASSIST_CODE_LIMIT)
    prompt = (f"{ask}\n文件: {path or '(未命名)'}\n诊断:\n{diagnostics or '（无）'}"
              f"\n--- 代码（第 {start}-{end} 行）---\n{snippet}")
    base_url = config["model"]["base_url"]
    model = config["model"].get("assist_model") or (
        "deepseek-chat" if "deepseek" in str(base_url) else
        config["model"]["model"])
    messages = [{"role": "system", "content": "你是代码助手，答案要短，指向具体行。"},
                {"role": "user", "content": prompt}]
    try:
        result = _chat(config, messages, key, model, ASSIST_MAX_TOKENS)
    except Exception:
        # 自定义 base_url 不一定有 deepseek-chat：退回主模型再试一次。
        result = _chat(config, messages, key, config["model"]["model"],
                       ASSIST_MAX_TOKENS)
    text = result.content or ""
    if not text.strip():
        raise ValueError("模型没有返回内容（可能被推理占满或超时），"
                         "请重试，或只选中要解释的那一段再试")
    return {"text": text, "edits": _parse_edits(text) if mode == "fix" else [],
            "tokens": result.total_tokens, "range": [start, end]}
