"""R32：assist 五参数链路（长文件抽取可达）。"""
import json
import urllib.request

from src.core import config as cfgmod
from src.harness import editor_api
from src.harness.webui import UIServer


def _server(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    return UIServer(tmp_path, cfgmod.load_config(), project=project, port=0)


def test_assist_accepts_line_and_extracts(tmp_path, monkeypatch):
    captured = {}

    class Result:
        content = "ok"
        total_tokens = 3

    def fake_chat(config, messages, key, model, max_tokens):
        captured["prompt"] = messages[-1]["content"]
        return Result()

    monkeypatch.setattr(editor_api, "api_key", lambda: "sk-test")
    monkeypatch.setattr(editor_api, "_chat", fake_chat)
    lines = [f"x{i} = {i}" for i in range(2000)]
    lines[500] = "def target():"
    lines[501] = "    return 42"
    server = _server(tmp_path)
    data = server.assist("explain", "\n".join(lines), "long.py", "", 501)
    assert data["range"][0] <= 501 <= data["range"][1]
    assert "def target" in captured["prompt"]
    assert len(captured["prompt"]) < 20000


def test_http_assist_with_line(tmp_path, monkeypatch):
    """HTTP 层回归：路由加 line 参数时服务方法必须同步，否则 TypeError 断连。"""
    class Result:
        content = "ok"
        total_tokens = 3

    monkeypatch.setattr(editor_api, "api_key", lambda: "sk-test")
    monkeypatch.setattr(editor_api, "_chat",
                        lambda *a, **k: Result())
    server = _server(tmp_path)
    base = server.start()
    try:
        body = json.dumps({"mode": "explain", "code": "print(1)\n",
                           "path": "a.py", "line": 1}).encode("utf-8")
        req = urllib.request.Request(base + "/api/assist", data=body,
                                     headers={"Content-Type": "application/json"},
                                     method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200 and payload["range"][0] == 1
    finally:
        server.stop()
