"""4xx 重试前的自查：先分清"我这边的问题"还是"对面偶发"。

为什么需要这一层：
    传统语义里 4xx = 客户端错误，改了请求再发，所以默认不该重试。
    但现实里 40x 有大量偶发情况 —— 网关抖动、鉴权缓存未同步、
    限流误判、代理拦截 —— 这些重试一次就好。

    盲目重试有害：401 / 402 重试十次纯属浪费，还会让用户以为"正在修复"，
    实际上 Key 错了、没钱了，重试一万次也不会变对。
    一律不重试又白白丢掉本可以成功的请求。

    所以策略是：**先自查，能确诊的就别重试；确诊不了的、且网络本身
    没问题的，按上限重试。** —— 即"自查没问题才重试"。
"""
from __future__ import annotations

import os
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

# 各类 4xx 的说明文案 —— 报错时告诉用户"该干什么"。
DIAGNOSED_4XX: dict[int, str] = {
    401: "API Key 无效或缺失（检查 Key 是否填对、是否过期）",
    402: "账号余额不足（请先充值）",
    403: "请求被目标站点拒绝（安全策略或权限）",
    404: "目标不存在（页面找不到或接口路径错误）",
}

# 一次都不重试的：重试一万次也不会变对，只会让用户干等。
#   402 没钱 / 403 被拒 / 404 不存在 —— 都是确定性结论。
NO_RETRY_STATUS = frozenset({402, 403, 404})

# 401 单列：它**可以重试几次**。鉴权缓存未同步、网关抖动都会偶发 401，
# 一次就放弃会误杀。但 Key 真错了重试也没用，所以给很小的上限（3 次）——
# 既救得回偶发情况，又不让填错 Key 的用户干等十轮退避。
RETRY_LIMITS: dict[int, int] = {401: 3}

# 其余状态码的上限。40x 的偶发性质决定它不该无限重试：
# 十次覆盖"网关抖动 / 缓存未同步"这类瞬时故障，再往上就是浪费时间。
MAX_RETRIES = 4


@dataclass
class Connectivity:
    """一次网络自查的结果。"""
    host: str = ""
    dns_ok: bool = False
    tcp_ok: bool = False
    proxy: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.dns_ok and self.tcp_ok

    def report(self) -> str:
        mark = lambda b: "OK" if b else "FAIL"
        lines = [f"网络自查 → {self.host or '(未知)'}: "
                 f"DNS {mark(self.dns_ok)} / TCP {mark(self.tcp_ok)}"]
        if self.proxy:
            lines.append(f"  检测到代理: {self.proxy}")
        if self.detail:
            lines.append(f"  {self.detail}")
        return "\n".join(lines)


def check_connectivity(url: str, timeout: float = 5.0) -> Connectivity:
    """做一次轻量网络自查：DNS 解析 + TCP 握手。

    只做这两件事是刻意的：
    - 不发业务请求、不消耗额度、不额外占用限流配额；
    - 其实"要不要重试"不需要再探测 HTTP —— 能收到 40x 本身就证明了
      网络是通的、服务是活着的，再发一个 HEAD 纯属多此一举。

    任何一步失败都不抛异常 —— 自查本身不该成为新的失败点，
    它只是给"要不要重试"提供判断依据。
    """
    result = Connectivity()
    try:
        parsed = urlparse(url)
        result.host = parsed.hostname or ""
    except Exception:
        result.detail = "URL 解析失败"
        return result

    # 代理环境：代理是最容易被忽略的 40x 来源（拦截、改写、鉴权）
    result.proxy = (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
                    or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or "")

    if not result.host:
        result.detail = "URL 中没有主机名"
        return result

    # 1) DNS
    try:
        ip = socket.gethostbyname(result.host)
        result.dns_ok = True
    except Exception as exc:
        result.detail = f"DNS 解析失败: {type(exc).__name__}"
        return result

    # 2) TCP 握手
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            result.tcp_ok = True
    except Exception as exc:
        result.detail = f"TCP 连接失败: {type(exc).__name__}"
    return result


# 结构性 400 的报文特征：请求体格式非法，重试不会变对。
# 典型：tool_calls / tool 消息配对错误、messages 结构非法。
STRUCTURAL_400_MARKERS = (
    "tool_calls", "tool_call_id", "must be a response",
    "messages", "role", "function",
)


def is_structural_400(status: int, body: str = "") -> bool:
    """HTTP 400 是否属于“请求体非法”，而不是可重试的偶发问题。"""
    if status != 400:
        return False
    text = (body or "").lower()
    return any(marker in text for marker in STRUCTURAL_400_MARKERS)


def classify(status: int, body: str = "") -> tuple[bool, str]:
    """判断一个状态码是否属于"已登记的问题类型"，并给出说明文案。

    注意：确诊 ≠ 不重试。401 有明确说明，但仍会重试几次（见 RETRY_LIMITS）。
    """

    return (True, DIAGNOSED_4XX[status]) if status in DIAGNOSED_4XX else (False, "")


def should_retry(status: int, connectivity: Connectivity | None = None,
                 body: str = "") -> tuple[bool, str]:
    """决定是否重试，以及不重试的原因（给调用方用于报错文案）。

    规则：
      1. 402 / 403 / 404 → 一次都不重试（确定性结论）；
      2. 网络本身就不通 → 不重试，报告网络问题；
      3. 其余（含 401）→ 重试，次数见 retry_limit。
    """
    if status in NO_RETRY_STATUS:
        return False, classify(status, body)[1]

    if connectivity is not None and not connectivity.ok:
        return False, (f"网络不可用（{connectivity.detail or 'DNS/TCP 不通'}），"
                       f"重试无意义，请先检查网络")

    return True, ""


def retry_limit(status: int, default: int = MAX_RETRIES) -> int:
    """某状态码最多重试几次。

    401 为什么是 3 次而不是 10 次：它既可能是偶发（值得救），
    也可能是 Key 真错了（重试无益）。3 次能在几秒内给出结论，
    又不至于让填错 Key 的用户干等十轮退避。
    """
    return min(RETRY_LIMITS.get(status, default), default)


def backoff_seconds(status: int, attempt: int) -> float:
    """重试前的退避秒数。

    4xx 用短退避：它多半是瞬时故障，等太久纯属浪费；
    5xx / 429 用指数退避：那些通常意味着对面真的在忙，要让出时间。

    10 次 4xx 总计约 30 秒内结束，不会让用户以为卡住了。
    """
    if status == 429 or status >= 500:
        return min(2 ** attempt, 30.0)
    return min(1.0 + attempt * 0.5, 5.0)
