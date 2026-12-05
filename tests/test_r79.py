"""R79：插件包导入/权限/安装/卸载，不执行代码。"""
from pathlib import Path

from src.harness import plugin_manager


def test_inspect_and_install_sample(tmp_path):
    sample = Path("dist/plugins/python-snippets.zip")
    assert sample.is_file()
    info = plugin_manager.inspect(tmp_path, str(sample))
    assert info["manifest"]["id"] == "forgehand.samples.python"
    assert info["files"] >= 2
    meta = plugin_manager.install(tmp_path, info["token"])
    assert meta["manifest"]["id"] == "forgehand.samples.python"
    rows = plugin_manager.listing(tmp_path)
    assert rows and rows[0]["manifest"]["id"] == "forgehand.samples.python"
    assert plugin_manager.remove(tmp_path, "forgehand.samples.python") is True


def test_inspect_rejects_non_zip(tmp_path):
    f = tmp_path / "x.txt"; f.write_text("no", encoding="utf-8")
    try:
        plugin_manager.inspect(tmp_path, str(f))
    except ValueError as exc:
        assert ".zip" in str(exc)
    else:
        raise AssertionError("must reject")
