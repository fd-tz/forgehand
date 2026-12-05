"""R54：一键导出日志（zip，脱敏）。"""
import zipfile

from src.harness import log_export


def test_export_bundles_logs_and_sanitizes_config(tmp_path):
    (tmp_path / "app.log").write_text("hello\n", encoding="utf-8")
    (tmp_path / ".agent_logs").mkdir()
    (tmp_path / ".agent_logs" / "a.jsonl").write_text('{"x":1}\n', encoding="utf-8")
    (tmp_path / ".harness" / "events").mkdir(parents=True)
    (tmp_path / ".harness" / "events" / "T-1.jsonl").write_text('{"seq":1}\n', encoding="utf-8")
    (tmp_path / ".harness" / "tasks.json").write_text("{}", encoding="utf-8")
    config = {"model": {"base_url": "https://api.deepseek.com",
                        "api_key": "sk-secret", "model": "deepseek-flash"}}
    out = tmp_path / "out"
    result = log_export.export(tmp_path, config, dest_dir=out)
    target = result["path"]
    assert result["files"] >= 3 and result["bytes"] > 0
    with zipfile.ZipFile(target) as zf:
        names = zf.namelist()
        assert "app.log" in names
        assert any(name.startswith("logs/") for name in names)
        assert any(name.startswith("events/") for name in names)
        sanitized = zf.read("config.sanitized.json").decode("utf-8")
    assert "sk-secret" not in sanitized
    assert "api.deepseek.com" in sanitized


def test_page_has_export_logs_button():
    from src.harness.webui_page import PAGE

    assert "exportLogs" in PAGE and "/api/export-logs" in PAGE
