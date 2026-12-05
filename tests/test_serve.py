"""P3 --serve：本地实时日志面板。"""
import json
import urllib.request

from src.core import serve


def test_latest_log_and_load_events(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    path = logs / "20260101-000000.jsonl"
    path.write_text(
        json.dumps({"ts": 1.0, "level": "INFO", "stage": "round",
                    "message": "开始", "task_id": "T-1"}) + "\n"
        + json.dumps({"ts": 2.0, "level": "ERROR", "stage": "abort",
                      "message": "停了", "task_id": "T-1"}) + "\n"
        + "not-json\n",
        encoding="utf-8")
    assert serve.latest_log(logs) == path
    events = serve.load_events(path, after=1.0)
    assert len(events) == 1 and events[0]["message"] == "停了"


def test_server_serves_page_and_events(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "20260101-000000.jsonl").write_text(
        json.dumps({"ts": 1.0, "level": "INFO", "stage": "round",
                    "message": "live-ok", "task_id": "T-1"},
                   ensure_ascii=False) + "\n",
        encoding="utf-8")

    server, thread = serve.start_server(logs, port=0)
    try:
        port = server.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
            assert "Forgehand" in r.read().decode("utf-8")
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/events", timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
        assert data["events"][0]["message"] == "live-ok"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
