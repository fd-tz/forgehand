"""4xx 自查与重试策略测试。

要守住的边界：
- 自查能确诊的（401/402）一次都不重试 —— 重试一万次也不会变对；
- 网络本身不通时不重试 —— 重试无意义，且会让用户以为"正在修复"；
- 网络没问题时 4xx 按上限重试，且**次数真的用满**；
- 重试必须能终止，不能挂死。
"""
import urllib.error

import pytest

from src.core import llm, netcheck

GOOD = netcheck.Connectivity(host="api.deepseek.com", dns_ok=True, tcp_ok=True)
BAD = netcheck.Connectivity(host="api.deepseek.com", dns_ok=False, tcp_ok=False,
                            detail="DNS 解析失败")


def http_error(status: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "http://x", status, "err", {}, __import__("io").BytesIO(b"{}"))


# ==================== 1. 分类：什么算"自查能确诊" ====================

def test_401_is_diagnosed_but_retryable():
    """401 有明确说明，但仍可重试 —— 鉴权缓存未同步会偶发 401。

    这里刻意区分"有说明"和"不重试"两件事：以前两者绑死，
    导致一次偶发 401 就直接放弃任务。
    """
    diagnosed, reason = netcheck.classify(401)
    assert diagnosed is True
    assert "Key" in reason
    assert netcheck.should_retry(401, GOOD)[0] is True


def test_402_is_diagnosed_and_mentions_topup():
    diagnosed, reason = netcheck.classify(402)
    assert diagnosed is True
    assert "充值" in reason, "402 必须提示充值，否则用户不知道该干什么"


def test_other_4xx_is_not_diagnosed():
    """400/408/409/422/429 不确诊 —— 它们可能是瞬时故障，重试有意义。"""
    for status in (400, 408, 409, 422, 429):
        diagnosed, _ = netcheck.classify(status)
        assert diagnosed is False, f"{status} 不该被当成确诊问题"


def test_403_and_404_are_diagnosed():
    """403/404 确诊为"重试无用"。

    页面不存在就是不存在，被安全策略拒绝也不会因为多试几次就放行。
    重试十次只是让用户干等三十秒，最后还是同一个结果 ——
    所以这两个明确排除在重试之外。
    """
    for status in (403, 404):
        diagnosed, reason = netcheck.classify(status)
        assert diagnosed is True, f"{status} 应被确诊"
        assert reason


def test_5xx_is_not_diagnosed():
    assert netcheck.classify(500)[0] is False


# ==================== 2. 重试决策 ====================

def test_deterministic_status_never_retried():
    """402/403/404 一次都不重试，哪怕网络再好 —— 确定性结论。"""
    for status in (402, 403, 404):
        assert netcheck.should_retry(status, GOOD)[0] is False


def test_retry_limits_per_status():
    """401 只试 3 次：既救得回偶发，又不让填错 Key 的人干等十轮。"""
    assert netcheck.retry_limit(401) == 3
    assert netcheck.retry_limit(400) == netcheck.MAX_RETRIES
    assert netcheck.retry_limit(500) == netcheck.MAX_RETRIES
    # 调用方给更小的上限时要尊重
    assert netcheck.retry_limit(400, default=2) == 2
    assert netcheck.retry_limit(401, default=2) == 2


def test_network_down_never_retried():
    """网络不通时重试无意义 —— 报错说清是网络问题。"""
    retry, why = netcheck.should_retry(400, BAD)
    assert retry is False
    assert "网络不可用" in why


def test_healthy_network_retries_4xx():
    for status in (400, 408, 409, 422, 429):
        retry, why = netcheck.should_retry(status, GOOD)
        assert retry is True, f"{status} 在网络正常时应重试"
        assert why == ""


def test_retry_limit_is_four():
    """上限 4 次（原为 10）。

    为什么降：服务端稳定时 10 次退避累加要几分钟，用户只看到"一直在转"。
    4 次足够覆盖偶发故障，且另有 max_total_backoff_seconds 封顶。
    """
    assert netcheck.MAX_RETRIES == 4


# ==================== 3. 退避 ====================

def test_4xx_backoff_stays_short():
    """4xx 多半是瞬时故障，等太久纯属浪费。"""
    delays = [netcheck.backoff_seconds(404, i) for i in range(10)]
    assert max(delays) <= 5.0, f"4xx 退避过久: {delays}"
    assert sum(delays) < 60, "十次 4xx 重试总等待应在一分钟内"


def test_5xx_backoff_grows_exponentially():
    """5xx/429 对面可能真的在忙，要让出时间。"""
    assert netcheck.backoff_seconds(500, 0) < netcheck.backoff_seconds(500, 3)
    assert netcheck.backoff_seconds(429, 3) > netcheck.backoff_seconds(404, 3)


def test_backoff_is_capped():
    """指数退避必须封顶，否则第 10 次要等几百秒。"""
    assert netcheck.backoff_seconds(500, 20) <= 30.0


# ==================== 4. 自查本身不抛异常 ====================

def test_check_connectivity_never_raises():
    """自查是判断依据，不该自己变成新的失败点。"""
    for url in ("", "not a url", "http://", "https://definitely.invalid.host"):
        result = netcheck.check_connectivity(url, timeout=0.1)
        assert isinstance(result, netcheck.Connectivity)


def test_connectivity_ok_requires_both_dns_and_tcp():
    assert netcheck.Connectivity(dns_ok=True, tcp_ok=False).ok is False
    assert netcheck.Connectivity(dns_ok=False, tcp_ok=True).ok is False
    assert GOOD.ok is True


def test_connectivity_detects_proxy(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy:8080")
    result = netcheck.check_connectivity("https://api.deepseek.com", timeout=0.1)
    assert "proxy" in result.proxy


def test_report_is_readable():
    text = BAD.report()
    assert "DNS" in text and "TCP" in text
    assert "FAIL" in text


# ==================== 5. llm.chat 端到端 ====================

def _patch_llm(monkeypatch, status, connectivity):
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        raise http_error(status)

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(llm.time, "sleep", lambda *_: None)
    monkeypatch.setattr(llm.netcheck, "check_connectivity",
                        lambda *a, **k: connectivity)
    return calls


def test_llm_401_retries_three_times(monkeypatch):
    """401 重试 3 次：救得回偶发，又不会让填错 Key 的人干等十轮。"""
    calls = _patch_llm(monkeypatch, 401, GOOD)
    with pytest.raises(llm.LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}], "sk-bad")
    assert calls["n"] == 3
    assert "Key" in str(exc.value), "耗尽后仍要说明是 Key 的问题"


def test_llm_401_succeeds_on_retry(monkeypatch):
    """偶发 401 能被重试救回 —— 这正是允许重试的意义。"""
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise http_error(401)
        payload = (b'{"choices":[{"message":{"content":"ok"}}],'
                   b'"usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}')
        return __import__("io").BytesIO(payload)

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(llm.time, "sleep", lambda *_: None)
    monkeypatch.setattr(llm.netcheck, "check_connectivity", lambda *a, **k: GOOD)
    assert llm.chat([{"role": "user", "content": "hi"}], "sk-x").content == "ok"
    assert calls["n"] == 2


def test_llm_404_fails_immediately(monkeypatch):
    """404 一次就失败 —— 重试十次只是干等。"""
    calls = _patch_llm(monkeypatch, 404, GOOD)
    with pytest.raises(llm.LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}], "sk-x")
    assert calls["n"] == 1
    assert "不存在" in str(exc.value)


def test_llm_402_fails_immediately(monkeypatch):
    calls = _patch_llm(monkeypatch, 402, GOOD)
    with pytest.raises(llm.LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}], "sk-x")
    assert calls["n"] == 1
    assert "充值" in str(exc.value)


def test_llm_4xx_retries_up_to_limit(monkeypatch):
    """网络没问题的 4xx 真的重试用满上限。"""
    calls = _patch_llm(monkeypatch, 400, GOOD)
    with pytest.raises(llm.LLMError):
        llm.chat([{"role": "user", "content": "hi"}], "sk-x")
    assert calls["n"] == netcheck.MAX_RETRIES


def test_llm_no_retry_when_network_down(monkeypatch):
    calls = _patch_llm(monkeypatch, 400, BAD)
    with pytest.raises(llm.LLMError) as exc:
        llm.chat([{"role": "user", "content": "hi"}], "sk-x")
    assert calls["n"] == 1
    assert "网络不可用" in str(exc.value)


def test_llm_5xx_retries(monkeypatch):
    calls = _patch_llm(monkeypatch, 500, GOOD)
    with pytest.raises(llm.LLMError):
        llm.chat([{"role": "user", "content": "hi"}], "sk-x")
    assert calls["n"] == netcheck.MAX_RETRIES


def test_llm_succeeds_on_second_try(monkeypatch):
    """重试的意义：第一次 40x，第二次成功 —— 请求不该被白白丢掉。"""
    calls = {"n": 0}

    def fake_urlopen(request, timeout=None):
        calls["n"] += 1
        # 用 400 而不是 404：404 已被确诊为"重试无用"，这里要演示的是
        # 可重试的那类 4xx —— 第一次失败、第二次成功
        if calls["n"] == 1:
            raise http_error(400)
        payload = b'{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}'
        return __import__("io").BytesIO(payload)

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(llm.time, "sleep", lambda *_: None)
    monkeypatch.setattr(llm.netcheck, "check_connectivity", lambda *a, **k: GOOD)

    result = llm.chat([{"role": "user", "content": "hi"}], "sk-x")
    assert result.content == "ok"
    assert calls["n"] == 2
