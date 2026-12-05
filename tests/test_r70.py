"""R70：VS Code 式快速打开与标签页。"""
from src.core import config as cfgmod
from src.harness import quick_api
from src.harness.webui import UIServer


def test_quick_api_modes(tmp_path):
    project = tmp_path / "proj"; project.mkdir()
    (project / "a.py").write_text("def hello():\n    pass\n", encoding="utf-8")
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    files = quick_api.handle(server, "/api/quick-open", {"q": ["a.p"]})
    assert files["items"][0]["path"] == "a.py"
    search = quick_api.handle(server, "/api/search", {"q": ["hello"]})
    assert search["items"][0]["path"] == "a.py"
    outline = quick_api.handle(server, "/api/outline", {"path": ["a.py"]})
    assert outline["items"][0]["name"] == "hello"


def test_page_has_quick_open_and_tabs():
    from src.harness.webui_page import PAGE
    for anchor in ("quickPalette", "quickInput", "fileTabs", "openTabs", "Ctrl+Shift+F", "/api/quick-open"):
        assert anchor in PAGE, anchor
