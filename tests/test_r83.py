"""R83：官方插件 RSA 验签与第三方分级。"""
from pathlib import Path
import zipfile

from src.harness import plugin_manager


def test_signed_sample_is_official(tmp_path):
    info = plugin_manager.inspect(tmp_path, "dist/plugins/python-snippets.zip")
    assert info["official"] is True


def test_unsigned_sample_is_third_party(tmp_path):
    src = Path("dist/plugins/python-snippets.zip")
    unsigned = tmp_path / "unsigned.zip"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(unsigned, "w") as zout:
        for item in zin.infolist():
            if item.filename != "signature.sig":
                zout.writestr(item, zin.read(item))
    info = plugin_manager.inspect(tmp_path, str(unsigned))
    assert info["official"] is False


def test_tampered_signature_is_rejected(tmp_path):
    src = Path("dist/plugins/python-snippets.zip")
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(bad, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item)
            if item.filename == "index.json":
                data = data.replace(b"pathlib", b"pathlib-x", 1)
            zout.writestr(item, data)
    try:
        plugin_manager.inspect(tmp_path, str(bad))
    except ValueError as exc:
        assert "签名" in str(exc)
    else:
        raise AssertionError("tampered package must be rejected")
