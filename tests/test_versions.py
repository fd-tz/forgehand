"""当前版 / 版本历史 / 一键回滚（CHG-27 连续写闭环）。"""
import pytest

from src.harness import versions


def test_record_and_list_versions(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "src").mkdir()
    (ws / "src" / "a.py").write_text("v1\n", encoding="utf-8")
    assert versions.record(tmp_path, "T-1", ws, "src/a.py") == 1
    (ws / "src" / "a.py").write_text("v2\n", encoding="utf-8")
    assert versions.record(tmp_path, "T-1", ws, "src/a.py") == 2
    items = versions.listing(tmp_path, "T-1")
    assert [item["version"] for item in items] == [2, 1]
    assert items[0]["files"] == ["src/a.py"]


def test_rollback_restores_previous_content(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("v1\n", encoding="utf-8")
    versions.record(tmp_path, "T-1", ws, "a.py")
    (ws / "a.py").write_text("v2\n", encoding="utf-8")
    versions.record(tmp_path, "T-1", ws, "a.py")
    restored = versions.rollback(tmp_path, "T-1", ws, 1)
    assert restored == ["a.py"]
    assert (ws / "a.py").read_text(encoding="utf-8") == "v1\n"


def test_rejects_missing_and_bad_paths(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("x\n", encoding="utf-8")
    assert versions.record(tmp_path, "T-1", ws, "../a.py") == 0
    with pytest.raises(ValueError):
        versions.rollback(tmp_path, "T-1", ws, 99)


def test_page_has_version_history_ui():
    from src.harness.webui_page import PAGE

    for anchor in ("showVersions", "rollbackTask", "版本历史", "/api/rollback"):
        assert anchor in PAGE, anchor


def test_workspace_manifest_json_still_versioned_and_rolled_back(tmp_path):
    """版本元数据用 meta.json；工作区里的 manifest.json 不能被吞掉。"""
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True)
    (ws / "src" / "manifest.json").write_text('{"v":1}', encoding="utf-8")
    assert versions.record(tmp_path, "T-1", ws, "src/manifest.json") == 1
    (ws / "src" / "manifest.json").write_text('{"v":2}', encoding="utf-8")
    restored = versions.rollback(tmp_path, "T-1", ws, 1)
    assert restored == ["src/manifest.json"]
    assert (ws / "src" / "manifest.json").read_text(encoding="utf-8") == '{"v":1}'


def test_root_manifest_json_is_not_clobbered_by_metadata(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "manifest.json").write_text('{"root":1}', encoding="utf-8")
    versions.record(tmp_path, "T-1", ws, "manifest.json")
    folder = tmp_path / ".harness" / "versions" / "T-1" / "0001"
    assert (folder / "manifest.json").read_text(encoding="utf-8") == '{"root":1}'
    assert (folder / "meta.json").is_file()


def test_versions_are_pruned_to_thirty(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("0\n", encoding="utf-8")
    for index in range(35):
        (ws / "a.py").write_text(f"v{index}\n", encoding="utf-8")
        versions.record(tmp_path, "T-1", ws, "a.py")
    items = versions.listing(tmp_path, "T-1")
    assert len(items) == 30
    assert items[0]["version"] == 35
    assert items[-1]["version"] == 6


def test_record_rejects_absolute_path(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "a.py").write_text("x", encoding="utf-8")
    assert versions.record(tmp_path, "T-1", ws, str(ws / "a.py")) == 0
