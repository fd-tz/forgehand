"""插件 ZIP 安全导入的恶意样本测试。"""
import json
import stat
import zipfile
from pathlib import Path

import pytest

from src.harness.plugin_package import inspect_manifest, safe_extract_zip


def make_zip(path: Path, entries: list[tuple[str, bytes]]):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return path


def test_valid_zip(tmp_path):
    z = make_zip(tmp_path / "ok.zip", [("manifest.json", b"{}"), ("a/b.txt", b"hi")])
    out = safe_extract_zip(z, tmp_path / "tmp")
    assert "a/b.txt" in out and (tmp_path / "tmp/a/b.txt").read_text() == "hi"


@pytest.mark.parametrize("name", ["../evil.py", "/abs.py", "a\\..\\evil.py"])
def test_reject_traversal(tmp_path, name):
    z = make_zip(tmp_path / "bad.zip", [(name, b"x")])
    with pytest.raises(ValueError):
        safe_extract_zip(z, tmp_path / "tmp")
    assert not (tmp_path / "evil.py").exists()


def test_reject_symlink(tmp_path):
    z = tmp_path / "link.zip"
    with zipfile.ZipFile(z, "w") as zf:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, b"/etc/passwd")
    with pytest.raises(ValueError, match="软链接"):
        safe_extract_zip(z, tmp_path / "tmp")


def test_reject_too_many_files(tmp_path):
    z = make_zip(tmp_path / "many.zip", [(f"f{i}.txt", b"x") for i in range(5)])
    with pytest.raises(ValueError, match="文件数量"):
        safe_extract_zip(z, tmp_path / "tmp", max_files=3)


def test_reject_over_size(tmp_path):
    z = make_zip(tmp_path / "big.zip", [("big.txt", b"a" * 4096)])
    with pytest.raises(ValueError, match="总字节"):
        safe_extract_zip(z, tmp_path / "tmp", max_total_bytes=1024)


def test_manifest_ok(tmp_path):
    data = {"id": "forgehand.plugin.java", "name": "Java", "version": "1.0.0",
            "entry_point": "main.py",
            "permissions": {"network": True, "file_write": "plugins/java_env/",
                            "execute_command": False}}
    (tmp_path / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    assert inspect_manifest(tmp_path)["id"] == data["id"]


def test_manifest_missing_bad_id_permissions(tmp_path):
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="缺少必需字段"):
        inspect_manifest(tmp_path)
    (tmp_path / "manifest.json").write_text("{bad", encoding="utf-8")
    with pytest.raises(ValueError, match="解析失败"):
        inspect_manifest(tmp_path)
    data = {"id": "../x", "name": "x", "version": "1", "entry_point": "main.py"}
    (tmp_path / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="id"):
        inspect_manifest(tmp_path)
    data = {"id": "x.y", "name": "x", "version": "1", "entry_point": "main.py",
            "permissions": {"network": "yes"}}
    (tmp_path / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="布尔"):
        inspect_manifest(tmp_path)
