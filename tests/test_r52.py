"""R52：DSH 兼容层——只读发现 skills / 插件清单，不执行 Cordis。"""
import json
from pathlib import Path

from src.core import config as cfgmod
from src.harness import capabilities, dsh_compat
from src.harness.webui import UIServer


def test_reads_dsh_skill_markdown(tmp_path, monkeypatch):
    monkeypatch.setattr(dsh_compat, "_skill_dirs",
                        lambda root: [("project-dsh", Path(root) / ".dsh" / "skills")])
    skill = tmp_path / ".dsh" / "skills" / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: 演示技能\nwhen-to-use: 测试时\n---\n\n正文\n",
        encoding="utf-8")
    data = dsh_compat.scan(tmp_path)
    assert data["counts"]["skills"] == 1
    item = data["skills"][0]
    assert item["name"] == "demo" and item["description"] == "演示技能"
    assert item["read_only"] and data["runtime"] == "none"


def test_lists_dsh_plugin_without_running(tmp_path):
    plugin = tmp_path / ".dsh" / "plugins" / "dsh-demo"
    plugin.mkdir(parents=True)
    (plugin / "package.json").write_text(json.dumps({
        "name": "dsh-demo", "version": "1.0.0",
        "keywords": ["dsh-plugin"], "dsh": {"bundle": "a.yml"},
    }), encoding="utf-8")
    data = dsh_compat.scan(tmp_path)
    assert data["counts"]["plugins"] == 1
    assert data["plugins"][0]["runtime"] == "cordis-not-executed"
    assert data["plugins"][0]["has_dsh_field"] is True


def test_capabilities_includes_compat(tmp_path):
    data = capabilities.build(tmp_path, cfgmod.load_config())
    assert data["compat"]["dsh"]["runtime"] == "none"
    assert data["mounted"]["dsh_skills_read"] is True
    assert data["mounted"]["dsh_runtime"] is False


def test_dsh_http(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    server = UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)
    base = server.start()
    try:
        import urllib.request
        with urllib.request.urlopen(base + "/api/dsh", timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        assert r.status == 200 and data["runtime"] == "none"
    finally:
        server.stop()
