"""R63：锻炉余额读取余额 + 本次 token/剩余。"""
from src.core import config as cfgmod
from src.harness import balance
from src.harness.tasks import Task
from src.harness.webui import UIServer


def _server(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    return UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)


def test_balance_status_has_money_and_tokens(tmp_path, monkeypatch):
    server = _server(tmp_path)
    server.store.add(Task("T-1", "x", status="in_progress", spent_tokens=1200))
    monkeypatch.setattr(balance, "fetch", lambda key, timeout=15: {
        "total": 26.67, "granted": 0.0, "topped_up": 26.67, "currency": "CNY"})
    data = balance.status(server, "T-1")
    assert data["ok"] is True
    assert data["balance"]["total"] == 26.67
    assert data["task_tokens"] == 1200
    assert data["task_remaining"] == data["task_limit"] - 1200


def test_balance_observes_daily_decrease(tmp_path, monkeypatch):
    server = _server(tmp_path)
    monkeypatch.setattr(balance, "fetch", lambda key, timeout=15: {
        "total": 10.0, "granted": 0, "topped_up": 10.0, "currency": "CNY"})
    balance.observe(server.root, 10.0)
    assert balance.observe(server.root, 9.25) == 0.75


def test_page_has_whale_widget():
    from src.harness.webui_page import PAGE
    for anchor in ("whaleWidget", "whaleBubble", "refreshBalance", "toggleWhale", "/api/balance"):
        assert anchor in PAGE, anchor
