"""只读资源库：目录 + index.json，显式接入，不执行代码。"""
import json

import pytest

from src.harness import resources


def make_pack(root, pack_id="icon-pack", files=("icons/a.png",), bad=False):
    directory = root / pack_id
    for rel in files:
        target = directory / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x", encoding="utf-8")
    if bad:
        (directory / "evil.py").write_text("print(1)", encoding="utf-8")
    manifest = {
        "id": pack_id, "name": "图标包", "license": "MIT",
        "owner": "me", "origin": "local",
        "items": [{"path": rel, "name": rel} for rel in files]
        + ([{"path": "evil.py", "name": "evil"}] if bad else []),
    }
    (directory / "index.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return directory


def test_add_list_remove(tmp_path):
    pack = make_pack(tmp_path)
    added = resources.add(tmp_path, pack)
    assert added["id"] == "icon-pack"
    listed = resources.listing(tmp_path)
    assert listed[0]["count"] == 1 and listed[0]["exists"] is True
    assert resources.remove(tmp_path, "icon-pack") is True
    assert resources.listing(tmp_path) == []


def test_reject_executable(tmp_path):
    pack = make_pack(tmp_path, bad=True)
    with pytest.raises(ValueError, match="可执行"):
        resources.add(tmp_path, pack)


def test_reject_traversal(tmp_path):
    directory = tmp_path / "p"
    directory.mkdir()
    (tmp_path / "secret.txt").write_text("x", encoding="utf-8")
    (directory / "index.json").write_text(json.dumps(
        {"id": "p", "items": [{"path": "../secret.txt"}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        resources.add(tmp_path, directory)


def test_missing_manifest(tmp_path):
    directory = tmp_path / "empty"
    directory.mkdir()
    with pytest.raises(ValueError, match="index.json"):
        resources.add(tmp_path, directory)


def test_listing_flags_missing_files(tmp_path):
    pack = make_pack(tmp_path)
    resources.add(tmp_path, pack)
    (pack / "icons/a.png").unlink()
    listed = resources.listing(tmp_path)
    assert listed[0]["missing"] == 1


def test_handle_import_and_list(tmp_path):
    pack = make_pack(tmp_path)
    assert resources.handle(tmp_path, {"path": str(pack)}, "import")["ok"] is True
    data = resources.handle(tmp_path)
    assert data["packs"][0]["id"] == "icon-pack"


def test_page_has_resource_library():
    from src.harness.webui_page import PAGE

    for anchor in ("资源库", "addResource", "removeResource", "index.json"):
        assert anchor in PAGE


def make_snippet_pack(root, lang="cpp", items=None):
    directory = root / f"snip-{lang}"
    directory.mkdir(parents=True)
    data = {"id": f"snip-{lang}", "name": "补全", "type": "snippets",
            "language": lang,
            "items": items or [{"trigger": "vector",
                                "insert": "std::vector<int> v;"}]}
    (directory / "index.json").write_text(json.dumps(data, ensure_ascii=False),
                                          encoding="utf-8")
    return directory


def test_snippet_pack_is_listed_and_merged(tmp_path):
    resources.add(tmp_path, make_snippet_pack(tmp_path, "cpp"))
    second = make_snippet_pack(tmp_path / "b", "cpp",
                               [{"trigger": "cout", "insert": "std::cout;"}])
    second_data = json.loads((second / "index.json").read_text(encoding="utf-8"))
    second_data["id"] = "snip-cpp-2"
    (second / "index.json").write_text(
        json.dumps(second_data, ensure_ascii=False), encoding="utf-8")
    resources.add(tmp_path, second)
    items = resources.snippets(tmp_path, "cpp")
    assert {item["trigger"] for item in items} == {"vector", "cout"}
    assert resources.snippets(tmp_path, "python") == []
    listed = [p for p in resources.listing(tmp_path) if p.get("type") == "snippets"]
    assert listed and all(p["missing"] == 0 for p in listed)


def test_snippet_pack_rejects_bad_language(tmp_path):
    with pytest.raises(ValueError, match="语言"):
        resources.add(tmp_path, make_snippet_pack(tmp_path, "rust"))


def test_editor_knows_cpp_and_plugin_snippets():
    from src.harness.webui_page import PAGE

    assert "clike" in PAGE and "cpp:" in PAGE
    assert "pluginSnippets" in PAGE
    assert "/api/snippets" in PAGE
