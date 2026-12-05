"""R42：模型自选 + 7 种界面语言 + 插件语言包。"""
import json
import urllib.request
from pathlib import Path

from src.core import config as cfgmod
from src.harness import i18n
from src.harness.webui import UIServer


def _http(base, path, method="GET", payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=body, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def test_default_follows_system(monkeypatch):
    monkeypatch.setattr(i18n, "system_language", lambda: "ja")
    assert i18n.catalog(Path(__file__), "auto")["effective"] == "ja"
    assert i18n.catalog(Path(__file__), "auto")["current"] == "auto"


def test_builtin_seven_locales():
    assert set(i18n.LOCALES) >= {"zh-CN", "en", "ja", "ko", "es", "fr", "de"}
    assert i18n.catalog.__name__ == "catalog"
    assert i18n.DEFAULT_LANG == "zh-CN"


def test_plugin_locale_pack(tmp_path):
    (tmp_path / ".harness" / "locales").mkdir(parents=True)
    (tmp_path / ".harness" / "locales" / "it.json").write_text(json.dumps({
        "code": "it", "name": "Italiano",
        "messages": {"pause": "Pausa", "stop": "Ferma"},
    }, ensure_ascii=False), encoding="utf-8")
    cat = i18n.catalog(tmp_path, "it")
    assert "it" in cat["locales"]
    assert cat["messages"]["pause"] == "Pausa"
    assert i18n.merged_messages(tmp_path, "it")["stop"] == "Ferma"


def test_model_and_lang_http(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    base = server.start()
    try:
        status, data = _http(base, "/api/i18n")
        assert status == 200 and data["i18n"]["current"] == "auto"
        assert data["i18n"]["effective"] in ("zh-CN", "en", "ja", "ko", "es", "fr", "de")
        assert len(data["i18n"]["locales"]) >= 7
        status, data = _http(base, "/api/lang", "POST", {"code": "en"})
        assert data["i18n"]["current"] == "en"
        status, data = _http(base, "/api/model", "POST", {
            "provider": "openai", "base_url": "https://api.openai.com/v1",
            "model": "gpt-4o-mini"})
        assert data["model"]["model"] == "gpt-4o-mini"
        status, data = _http(base, "/api/model")
        assert data["model"]["base_url"] == "https://api.openai.com/v1"
    finally:
        server.stop()


def test_page_has_language_and_model_ui():
    from src.harness.webui_page import PAGE

    for anchor in ("langSel", "modelPreset", "applyI18n", "saveModel", "/api/i18n"):
        assert anchor in PAGE, anchor
