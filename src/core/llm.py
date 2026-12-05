"""模型层：DeepSeek 对话调用 + token 计数。

只依赖标准库（urllib），第一版不需要额外装 HTTP 客户端。

重试策略：先自查，再决定重试与否。
    4xx 传统上不该重试（客户端错误），但现实里有大量偶发 40x
    （网关抖动、鉴权缓存未同步、代理拦截），不重试会白白丢掉本可成功的请求。
    所以改为：自查能确诊的（401/402）立即报错不重试，
    网络本身不通的也不重试（重试无意义），其余按 MAX_RETRIES 上限重试。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from . import netcheck

DEFAULT_BASE_URL = "https://api.deepseek.com"
# 保留仅为说明"哪些是服务端约定可重试的"；实际判定已交给 netcheck.should_retry
RETRY_STATUS = {408, 429, 500, 502, 503, 504}
MAX_RETRIES = netcheck.MAX_RETRIES


@dataclass
class ChatResult:
    """一次对话调用的结果。usage 缺失时用字符数粗估，绝不静默记 0。

    tool_calls 是官方 function calling 返回的调用列表（OpenAI 兼容格式），
    形如 [{"id":..., "function": {"name": ..., "arguments": "..."}}]。
    有它就不要再去猜 content 里的 JSON —— 那是靠 prompt 约定的脆弱写法。
    """
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    model: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    # cached_tokens：本次请求里**命中服务端前缀缓存**的输入 token 数。
    # 命中部分按折扣计价（DeepSeek 约一折），是"同样的钱能多跑几倍"的关键。
    # 主流 harness 实测命中率 96%，我们此前连这个数都没采 ——
    # 没有基线就无法判断 prompt 分层到底有没有效果，只能靠感觉。
    cached_tokens: int = 0

    @property
    def estimated(self) -> bool:
        return bool(self.raw.get("_estimated"))

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)


class LLMError(RuntimeError):
    """携带 HTTP 状态码的调用错误，便于上层判断是否可重试。"""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _estimate_tokens(text: str) -> int:
    """粗估：中英混合场景下约 1 token ≈ 2-4 字符，取 3 作为保守值。"""
    return max(1, len(text) // 3)


def chat(
    messages: list[dict[str, str]],
    api_key: str,
    model: str = "deepseek-flash",
    base_url: str = DEFAULT_BASE_URL,
    timeout: int = 120,
    max_retries: int = MAX_RETRIES,
    tool_choice: str = "auto",
    max_tokens: int = 0,
    max_total_backoff: float = 60.0,
    tools: list[dict[str, Any]] | None = None,
) -> ChatResult:
    """发起一次非流式对话。返回 ChatResult；失败抛 LLMError。

    tools 传了就走官方 function calling：模型会用标准 tool_calls 字段返回，
    格式稳定、参数有 schema 校验。不传则退回"prompt 约定输出 JSON"的老路 ——
    那条路模型容易自创格式（如 DSML 标记），只能靠正则猜，很脆弱。
    """
    url = base_url.rstrip("/") + "/chat/completions"
    body: dict[str, Any] = {"model": model, "messages": messages, "stream": False}
    # max_tokens 显式设上限：completion 无上限是隐性成本 ——
    # 模型一旦开始无节制输出（比如重写整个大文件），钱是直接漏掉的。
    # 留够正常一次工具调用的余量（4096），超出说明它在乱写，本就该截断。
    if max_tokens and max_tokens > 0:
        body["max_tokens"] = int(max_tokens)
    if tools:
        body["tools"] = tools
        # 默认 auto，不是 required。实测 deepseek-flash 处于思考模式，
        # 带 required 会直接 HTTP 400：
        # "Thinking mode does not support this tool_choice"。
        # 这会让**所有**模型调用失败，且单测是 mock 的，抓不到。
        # 需要强制工具调用时由配置显式指定，并先用真实 Key 验证模型支持。
        body["tool_choice"] = tool_choice
    payload = json.dumps(body).encode("utf-8")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    last_error: Exception | None = None
    # 网络自查只做一次：它是"要不要重试"的依据，不是每次重试都要重新确认。
    # 每次都查 DNS+TCP 会把重试拖得很慢，而且结论不会在几秒内变化。
    connectivity: netcheck.Connectivity | None = None
    # 实际次数按首个失败状态码收紧（401 只试 3 次），且不超过调用方给的上限。
    # 下限钳到 1：传 0 时 while 一次都不执行，最终报"调用失败（无状态码）"，
    # 看起来像网络问题，实际是自己把重试次数设成了 0。
    limit = max(1, max_retries)
    attempt = 0
    slept = 0.0
    # 用 while 而不是 for/range：limit 会在循环内按状态码收紧（401→3），
    # 而 range() 在循环开始时就把长度定死了，改 limit 根本不生效 ——
    # 这个坑第一版就踩了，表现为 401 照样跑满 10 次。
    while attempt < limit:
        request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = json.loads(response.read().decode("utf-8"))
            return _parse_response(data, model, messages)
        except urllib.error.HTTPError as exc:
            # 不能复用外层 body（那是请求体 dict）—— 覆盖它会让下一次循环
            # 用到被改过的变量，属于隐蔽的坑，这里用独立名字。
            err_body = exc.read().decode("utf-8", errors="replace")
            status = exc.code

            # 结构性 400（tool_calls / messages 配对错误）重试也不会变对，
            # 反而会把同一份非法请求再发 4 次（v1.3 R5）。
            if netcheck.is_structural_400(status, err_body):
                raise LLMError(
                    f"请求体非法（HTTP 400，不重试）：{err_body[:300]}", status
                ) from exc

            # 402/403/404 是确定性结论：重试一万次也不会变对，一次就报
            if status in netcheck.NO_RETRY_STATUS:
                raise LLMError(f"{netcheck.classify(status)[1]}（HTTP {status}）。",
                               status) from exc

            # 401 之类：重试几次，次数按状态码收紧（401 只 3 次）
            limit = min(limit, netcheck.retry_limit(status, max_retries))
            last_error = LLMError(f"HTTP {status}: {err_body[:400]}", status)

            # 4xx 先自查再决定：网络没问题的偶发 40x 才值得重试
            if 400 <= status < 500:
                if connectivity is None:
                    connectivity = netcheck.check_connectivity(url)
                retry, why = netcheck.should_retry(status, connectivity, err_body)
                if not retry:
                    raise LLMError(f"{why}（HTTP {status}）", status) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = LLMError(f"网络错误: {exc}")
        except json.JSONDecodeError as exc:
            raise LLMError(f"响应不是合法 JSON: {exc}") from exc

        attempt += 1
        if attempt < limit:
            wait = netcheck.backoff_seconds(
                getattr(last_error, "status", 0) or 500, attempt)
            # 总退避上限：指数退避到第 8 次已经要等 30 秒，
            # 累加起来几分钟。失败场景该早点告诉用户，而不是让他干等。
            if slept + wait > max_total_backoff:
                break
            slept += wait
            time.sleep(wait)

    # 重试耗尽时把"这是什么错"说清楚 —— 用户看的就是这一句。
    # 只给"调用失败（已重试 10 次）"的话，他既不知道是哪个状态码，
    # 也不知道该去查 Key、查余额还是等一会。这里三样都给。
    status = getattr(last_error, "status", None) or 0
    hint = netcheck.classify(status)[1]
    detail = str(last_error) if last_error else ""
    # 原始报文截一段：服务端常在 body 里给出比状态码更具体的原因
    body_hint = detail[:200] if detail and "HTTP" in detail else ""
    parts = [hint or "调用失败", f"HTTP {status}" if status else "无状态码"]
    if body_hint:
        parts.append(body_hint)
    parts.append(f"已重试 {limit} 次")
    raise LLMError("：".join([parts[0]]) + "（" + "；".join(parts[1:]) + "）",
                   status or None)


def _extract_cached_tokens(usage: dict[str, Any]) -> int:
    """从 usage 里取出命中的输入 token 数。

    独立成函数而不是内联：字段探测是纯逻辑，单独放出来好测，
    也让 _parse_response 保持在片段上限内（整段塞进去会被文档截断）。

    各家字段名不统一，按常见写法依次探测；都没有就记 0 ——
    **记 0 而不是猜**：猜出来的命中率会让人误判优化效果。
    """
    details = usage.get("prompt_tokens_details") or usage.get("prompt_cache_hit_tokens")
    if isinstance(details, dict):
        return int(details.get("cached_tokens", 0) or 0)
    if isinstance(details, (int, float)):
        return int(details)
    return 0


def _parse_response(data: dict[str, Any], model: str, messages: list[dict[str, str]]) -> ChatResult:
    """解析响应；usage 缺失时按字符粗估并在 raw 中标记。"""
    choices = data.get("choices") or []
    if not choices:
        raise LLMError(f"响应中没有 choices: {json.dumps(data)[:400]}")

    message = choices[0].get("message") or {}
    content = message.get("content") or ""
    # 官方 function calling：优先取结构化字段，不再靠正则从 content 里猜
    raw_calls = message.get("tool_calls") or []
    tool_calls: list[dict[str, Any]] = []
    for call in raw_calls:
        fn = (call.get("function") or {}) if isinstance(call, dict) else {}
        name = fn.get("name")
        if not name:
            continue
        tool_calls.append({
            "id": call.get("id", ""),
            "name": str(name),
            "arguments": fn.get("arguments", "") or "",
        })
    usage = data.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens", 0))
    completion_tokens = int(usage.get("completion_tokens", 0))
    total_tokens = int(usage.get("total_tokens", 0))

    cached_tokens = _extract_cached_tokens(usage)

    estimated = total_tokens == 0
    if estimated:
        prompt_tokens = sum(_estimate_tokens(m.get("content", "")) for m in messages)
        completion_tokens = _estimate_tokens(content)
        total_tokens = prompt_tokens + completion_tokens

    return ChatResult(
        content=content,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        model=data.get("model", model),
        tool_calls=tool_calls,
        cached_tokens=cached_tokens,
        raw={"_estimated": estimated},
    )
