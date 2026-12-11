"""R82：发布版本地 API Token 鉴权。"""
from src.harness import webauth


class H(dict):
    def get(self, k, default=None):
        return super().get(k, default)


def test_auth_requires_token():
    token = webauth.new_token()
    assert webauth.authorized(H(), (127, 8787), token, False) is True
    assert webauth.authorized(H(), (127, 8787), token, True) is False
    assert webauth.authorized(H(Cookie=f"fh_auth={token}"), (127, 8787), token, True) is True
    assert webauth.authorized(H(**{"X-Forgehand-Token": token}), (127, 8787), token, True) is True


def test_auth_rejects_bad_origin():
    token = "x" * 16
    h = H(Cookie=f"fh_auth={token}", Origin="http://evil.example")
    assert webauth.authorized(h, (127, 8787), token, True) is False
    h["Origin"] = "http://127.0.0.1:8787"
    assert webauth.authorized(h, (127, 8787), token, True) is True

    # FH-01：跨站请求可以不带 Origin；有 Sec-Fetch-Site 时必须拒绝。
    h.pop("Origin", None)
    h["Sec-Fetch-Site"] = "cross-site"
    assert webauth.authorized(h, (127, 8787), token, True, "POST") is False

    # 写操作没有 Origin/Referer/Sec-Fetch-Site 时也必须拒绝。
    h.pop("Sec-Fetch-Site", None)
    assert webauth.authorized(h, (127, 8787), token, True, "POST") is False

    # 浏览器同源 POST 会带 Origin；这里单独覆盖 Sec-Fetch-Site 分支。
    h["Sec-Fetch-Site"] = "same-origin"
    assert webauth.authorized(h, (127, 8787), token, True, "POST") is False
    h["X-Forgehand-CSRF"] = "1"
    assert webauth.authorized(h, (127, 8787), token, True, "POST") is True
    # 伪造 Referer 不能再绕过；只认 Origin / Sec-Fetch-Site。
    forged = H(Cookie=f"fh_auth={token}", **{"X-Forgehand-CSRF": "1",
                                            "Referer": "http://127.0.0.1:8787/"})
    assert webauth.authorized(forged, (127, 8787), token, True, "POST") is False
