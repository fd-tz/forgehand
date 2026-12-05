"""Python 标准库补全、插件说明书、欢迎页只弹一次。"""
import json

from src.core import config as cfgmod
from src.harness import pycompletion
from src.harness.webui_page import PAGE


def test_stdlib_modules_and_turtle_attrs():
    mods = pycompletion.modules()
    assert "turtle" in mods and "json" in mods and "pathlib" in mods
    attrs = pycompletion.attrs("turtle")
    assert "penup" in attrs and "pencolor" in attrs and "pendown" in attrs
    assert pycompletion.attrs("no_such_module_xyz") == []


def test_plugin_guide_is_bundled():
    text = pycompletion.guide()
    assert "index.json" in text
    assert "snippets" in text and "assets" in text


def test_page_uses_pylib_and_server_welcome():
    for anchor in ("loadPyLib", "ensurePyAttrs", "showPluginGuide",
                   "/api/pylib", "welcome_seen"):
        assert anchor in PAGE, anchor
    assert "forgehand-welcome" not in PAGE, "欢迎页不能再靠 localStorage 记住"
    assert 'id="welcomeHide"' not in PAGE


def test_config_has_welcome_flag():
    assert cfgmod.DEFAULT_CONFIG["ui"]["welcome_seen"] is False
    example = json.loads(cfgmod.EXAMPLE_PATH.read_text(encoding="utf-8"))
    assert example["ui"]["welcome_seen"] is False
