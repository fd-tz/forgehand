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
