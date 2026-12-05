"""P4 MCP 客户端：本地 stdio server 的初始化与工具调用。"""
import sys

import pytest

from src.core.mcp import MCPError, MCPManager


def write_server(path):
    path.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    data = json.loads(line)\n"
        "    method = data.get('method')\n"
        "    if method == 'initialize':\n"
        "        result = {'protocolVersion': '2024-11-05'}\n"
        "    else:\n"
        "        result = {'content': [{'type': 'text', 'text': 'mcp-ok'}]}\n"
        "    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': data['id'],"
        " 'result': result}) + '\\n')\n"
        "    sys.stdout.flush()\n",
        encoding="utf-8")


def test_mcp_call_roundtrip(tmp_path):
    server = tmp_path / "fake_mcp.py"
    write_server(server)
    manager = MCPManager({
        "enabled": True,
        "servers": {"fake": {"command": sys.executable,
                             "args": [str(server)]}},
    }, tmp_path)
    try:
        assert manager.available() == ["fake"]
        assert manager.call("fake", "echo", {"x": 1}) == "mcp-ok"
    finally:
        manager.close()


def test_mcp_disabled_and_unknown_server(tmp_path):
    manager = MCPManager({"enabled": False}, tmp_path)
    with pytest.raises(MCPError, match="未启用"):
        manager.call("fake", "echo", {})
    manager = MCPManager({"enabled": True, "servers": {}}, tmp_path)
    with pytest.raises(MCPError, match="未配置"):
        manager.call("fake", "echo", {})
