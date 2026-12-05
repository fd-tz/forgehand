"""R51：能力清单（capability manifest）——只读、可审计、带 revision。"""
import json
import urllib.request

from src.core import config as cfgmod
from src.harness import capabilities
from src.harness.webui import UIServer


def test_capability_manifest_shape(tmp_path):
    config = cfgmod.load_config()
    data = capabilities.build(tmp_path, config)
    assert data["product"] == "forgehand"
    assert data["revision"]
    assert set(data["tools"]) == {"code", "writing", "research"}
    assert "write_file" in data["tools"]["code"]["Coder"]
    assert data["mounted"]["plugin_runtime"] is False
    assert "zh-CN" in data["features"]["languages"]


def test_capabilities_http(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    base = server.start()
    try:
        with urllib.request.urlopen(base + "/api/capabilities", timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        assert r.status == 200 and data["revision"]
        assert data["model"]["model"]
    finally:
        server.stop()


def test_page_has_capability_modal():
    from src.harness.webui_page import PAGE

    assert "showCapabilities" in PAGE and "/api/capabilities" in PAGE
    assert "能力清单" in PAGE
