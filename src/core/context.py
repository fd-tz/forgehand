"""上下文工程：把"每步重发全历史"压成紧凑表示。

借的是 DeepSeek MLA 的思路 —— 但要说清楚借的是什么：

    MLA 不是"删掉一部分 KV Cache"，而是**用更低维的潜在向量承载同样的信息**。
    对应到这里，就不是"历史超了把中间扔掉"，而是**把已经发生的轮次压成
    结构化摘要行**：信息还在（做过什么、结果如何），但长度降一个数量级。

差别很实际：
    - 丢弃：模型不知道自己三分钟前写过 src/a.py，可能再写一遍；
    - 压缩：它看到 "[1] write_file(src/a.py) → 已写入 29 字符"，不会重复劳动。

为什么能确定性地做（不用再调一次模型去"总结"）：
    工具调用和结果是**结构化**的 —— 名字、参数、返回都有固定形状，
    直接按形状压成一行即可。再调模型去总结历史，等于为了省 token 先花 token，
    而且引入一次不可控的延迟。

第二件事是 MoE：稀疏激活 = 不是所有东西都进上下文。
    每个角色只加载自己需要的部分（工具已按角色裁剪，这里补上经验库按角色筛选）。
"""
from __future__ import annotations

import json
from typing import Any

# 工具名 → 摘要时取 args 里的哪个键作为"主语"
SUBJECT_KEYS = ("path", "command", "query", "url", "file")

# 压缩后每行的最大长度
LINE_LIMIT = 120


def _subject(args: dict | None) -> str:
    """从参数里挑最有信息量的那个值当主语。"""
    if not isinstance(args, dict):
        return ""
    for key in SUBJECT_KEYS:
        value = args.get(key)
        if value:
            text = str(value).strip()
            # 命令/路径可能很长，取尾部（文件名比完整路径有用）
            if len(text) > 40:
                text = "…" + text[-39:]
            return text
    return ""


def _one_line(text: str, limit: int = LINE_LIMIT) -> str:
    """压成一行，去换行与多余空白。"""
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[:limit] + "…"


def summarize_tool_call(name: str, args: dict | None) -> str:
    """把一次工具调用压成一行。"""
    subject = _subject(args)
    return f"{name}({subject})" if subject else f"{name}()"


def summarize_tool_result(output: str, limit: int = 80) -> str:
    """把工具返回压成一行。

    取**首行**：多数工具的输出第一行就是结论
    （"已写入 x"、"12 passed"、"HTTP 404"），后面是细节。
    失败信息保留得多一点 —— 模型要靠它决定下一步怎么改。
    """
    text = (output or "").strip()
    if not text:
        return "（无输出）"
    first = text.splitlines()[0]
    head = first[:limit]
    return head + "…" if len(first) > limit else head


def summarize_message(msg: dict[str, Any]) -> str | None:
    """把一条历史消息压成摘要行；不需要保留的返回 None。

    system 消息不压缩（它是规则，重写会丢约束），只保留第一条。
    """
    role = msg.get("role", "")
    content = msg.get("content", "") or ""

    if role == "system":
        return None                       # system 单独保留，不参与压缩
    if role == "tool":
        return summarize_tool_result(content)
    if role == "assistant":
        calls = msg.get("tool_calls") or []
        if calls:
            # 官方 function calling：从 function.arguments 还原工具名与参数
            parts = []
            for call in calls:
                func = call.get("function", {}) if isinstance(call, dict) else {}
                name = func.get("name", "?")
                try:
                    args = json.loads(func.get("arguments", "") or "{}")
                except json.JSONDecodeError:
                    args = {}
                parts.append(summarize_tool_call(name, args))
            return "调用 " + "；".join(parts)
        return _one_line(content, 60) if content.strip() else None
    if role == "user":
        return _one_line(content, 60) if content.strip() else None
    return None


def compact_history(messages: list[dict[str, Any]], keep_recent: int = 6
                    ) -> tuple[list[dict[str, Any]], int]:
    """把旧轮次压成一段结构化摘要，最近若干条保持原样。

    返回 (新消息列表, 被压缩的条数)。

    为什么保留最近几条**不压缩**：
        模型正在做的事（刚写完哪个文件、刚看到什么报错）必须原样可见，
        压成摘要会丢掉它正依赖的细节。压缩只针对"已经翻篇"的部分。

    为什么压缩成一段而不是逐条替换：
        逐条替换会让消息数量不变，只是每条变短；合成一段则条数也降下来。
        token 消耗既看字符数也看条数（每条都有 role/分隔符开销）。
    """
    if len(messages) <= keep_recent + 1:
        return messages, 0

    head: list[dict[str, Any]] = []
    index = 0
    # 开头连续的 system 消息整段保留 —— 它们是规则，不能压缩
    while index < len(messages) and messages[index].get("role") == "system":
        head.append(messages[index])
        index += 1

    tail_start = max(index, len(messages) - keep_recent)
    middle = messages[index:tail_start]
    if not middle:
        return messages, 0

    lines: list[str] = []
    for position, msg in enumerate(middle, 1):
        line = summarize_message(msg)
        if line:
            lines.append(f"[{position}] {line}")

    if not lines:
        return messages, 0

    if not _has_gain(messages, head, lines, tail_start):
        return messages, 0

    return head + [_summary_message(lines)] + messages[tail_start:], len(middle)


def _has_gain(messages: list[dict[str, Any]], head: list[dict[str, Any]],
              lines: list[str], tail_start: int) -> bool:
    """压缩是否有收益。

    内容本来就很短时（每条只有几十字），压成摘要反而更长 ——
    加了序号前缀和说明文字。这种时候保持原样，
    不做"为了压缩而压缩"的负优化。
    """
    probe = head + [{"role": "system", "content": "\n".join(lines)}]
    return estimate_chars(messages) > estimate_chars(probe + messages[tail_start:])


def _summary_message(lines: list[str]) -> dict[str, Any]:
    """摘要落进一条 system 消息。

    为什么用 system 而不是 user：system 角色的内容模型会当规则看待，
    比塞在 user 里更不容易被当成"用户新提的要求"。
    """
    return {
        "role": "system",
        "content": "（以下为此前步骤的紧凑记录，信息已保留但已压缩；"
                   "需要完整内容请重新调用工具读取，不要凭记忆写）\n"
                   + "\n".join(lines[-40:]),   # 只留最近 40 行，避免摘要本身膨胀
    }


def repair_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """修复 tool_calls 与 tool 消息的配对（v1.3 R5）。

    压缩 / 截断后最常见的事故：assistant 的 tool_calls 被压成文本，tool 结果
    却留下，下一次请求直接被服务端 400
    `role 'tool' must be a response to a preceding message with 'tool_calls'`。
    这里做两件事：
      1. 丢掉没有对应 tool_calls 的孤儿 tool 消息；
      2. 给缺失结果的 tool_call 补一条合成 tool 消息。
    不改变正常消息的内容与顺序。
    """
    repaired: list[dict[str, Any]] = []
    index = 0
    while index < len(messages):
        message = messages[index]
        repaired.append(message)
        calls = message.get("tool_calls") or []
        if message.get("role") != "assistant" or not calls:
            index += 1
            continue

        expected = [str(call.get("id", "")) for call in calls if isinstance(call, dict)]
        seen: set[str] = set()
        cursor = index + 1
        while cursor < len(messages) and messages[cursor].get("role") == "tool":
            tool_id = str(messages[cursor].get("tool_call_id", ""))
            if tool_id in expected and tool_id not in seen:
                repaired.append(messages[cursor])
                seen.add(tool_id)
            cursor += 1
        for tool_id in expected:
            if tool_id and tool_id not in seen:
                repaired.append({
                    "role": "tool", "tool_call_id": tool_id,
                    "content": "（工具结果缺失，已跳过；需要时请重新调用）",
                })
        index = cursor

    # 第二遍：drop 掉仍然没有前驱 assistant.tool_calls 的 tool 消息
    clean: list[dict[str, Any]] = []
    pending: set[str] = set()
    for message in repaired:
        role = message.get("role")
        if role == "assistant":
            pending = {str(call.get("id", "")) for call in message.get("tool_calls") or []
                       if isinstance(call, dict)}
            clean.append(message)
        elif role == "tool":
            tool_id = str(message.get("tool_call_id", ""))
            if tool_id in pending:
                pending.discard(tool_id)
                clean.append(message)
        else:
            pending = set()
            clean.append(message)
    return clean


def estimate_chars(messages: list[dict[str, Any]]) -> int:
    """估算消息列表的字符数。"""
    total = 0
    for msg in messages:
        total += len(msg.get("content", "") or "")
        for call in msg.get("tool_calls", []) or []:
            func = call.get("function", {}) if isinstance(call, dict) else {}
            total += len(func.get("arguments", "") or "")
    return total


# ==================== MoE：按角色裁剪 ====================

# 每个角色关心的经验类型。不相关的经验塞进 prompt 就是噪声 ——
# 噪声不仅浪费 token，还会稀释真正重要的规则。
ROLE_LESSON_KINDS: dict[str, tuple[str, ...]] = {
    "Planner": ("task_done", "plan_failed", "step_limit"),
    "Coder": ("verify_failed", "tool_error", "task_done"),
    "Tester": ("verify_failed", "test_missing"),
    "Reviewer": ("review_rejected", "quality_issue", "verify_failed"),
    "single": (),          # 单 Agent 不筛选，它得自己扛全部
}


def lessons_for_role(store: Any, role: str, keyword: str = "",
                     recent: int = 3, by_tag: int = 1,
                     max_chars: int = 400) -> str:
    """按角色取经验 —— 但**只取规则层**（CHG-17）。

    此前这里按角色把"最近的止损流水"塞进 prompt：撞一次预算就学一条
    "下次先拆小任务"，同一句重复 15 次，真正有用的规则反而被挤到末尾。
    现在事件层只喂快照与统计，进 prompt 的只有人工注入 / 验证过的规则，
    上限 3 条 / 400 字。ROLE_LESSON_KINDS 仍保留给事件层的统计口径用。
    """
    if not hasattr(store, "context_block"):
        return "（暂无历史经验）"
    text = store.context_block(keyword=keyword, recent=recent, by_tag=by_tag)
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n…（更多经验已省略）"
