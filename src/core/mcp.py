"""最小 MCP 客户端（P4）：本地 stdio server，配置驱动，默认关闭。

安全边界：
- 只能启动 config.mcp.servers 里显式写好的命令，模型不能传命令；
- 不经过 shell，不做 GUI 自动化；
- 返回值只保留文本 / 资源路径，绝不把 base64 图片塞回对话；
- 进程由 atexit 统一关闭，避免后台残留。
"""
from __future__ import annotations

import atexit
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from . import sandbox


class MCPError(RuntimeError):
    """MCP 调用失败。"""


class _Server:
    def __init__(self, name: str, spec: dict[str, Any], cwd: Path,
                 timeout: int = 30) -> None:
        self.name = name
        self.spec = spec
        self.cwd = cwd
        self.timeout = timeout
        self.proc: subprocess.Popen | None = None
        self._id = 0

    def start(self) -> None:
        if self.proc is not None:
            return
        command = [str(self.spec.get("command", ""))]
        command += [str(x) for x in self.spec.get("args", [])]
        if not command[0]:
            raise MCPError(f"MCP server {self.name} 缺少 command")
        try:
            self.proc = subprocess.Popen(
                command, cwd=str(self.cwd),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, bufsize=1,
                env=sandbox._safe_env(
                    {str(k): str(v) for k, v in (self.spec.get("env") or {}).items()}),
            )
        except OSError as exc:
            raise MCPError(f"MCP server {self.name} 启动失败: {exc}") from exc
        self.request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "forgehand", "version": "2.4.0"},
        })

    def request(self, method: str, params: dict | None = None) -> Any:
        if self.proc is None:
            self.start()
        assert self.proc is not None
        self._id += 1
        payload = {"jsonrpc": "2.0", "id": self._id, "method": method,
                   "params": params or {}}
        try:
            assert self.proc.stdin is not None
            self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            assert self.proc.stdout is not None
            line = self.proc.stdout.readline()
        except (OSError, ValueError) as exc:
            raise MCPError(f"MCP {self.name} 通信失败: {exc}") from exc
        if not line:
            raise MCPError(f"MCP {self.name} 无响应（进程可能已退出）")
        try:
            data = json.loads(line)
        except ValueError as exc:
            raise MCPError(f"MCP {self.name} 返回非 JSON: {line[:200]}") from exc
        if data.get("error"):
            raise MCPError(f"MCP {self.name} 错误: {data['error']}")
        return data.get("result")

    def call(self, tool: str, arguments: dict) -> str:
        result = self.request("tools/call", {"name": tool,
                                             "arguments": arguments or {}})
        content = (result or {}).get("content") if isinstance(result, dict) else None
        if not isinstance(content, list):
            return json.dumps(result, ensure_ascii=False)
        parts: list[str] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif item.get("type") == "resource":
                uri = str((item.get("resource") or {}).get("uri", ""))
                parts.append(f"[资源] {uri}")
            else:
                # 图片 / 音频等二进制一律只给类型，不给 base64。
                parts.append(f"[{item.get('type', '未知')}内容已省略]")
        return "\n".join(parts).strip() or "（MCP 无文本输出）"

    def close(self) -> None:
        if self.proc is None:
            return
        try:
            self.proc.terminate()
            self.proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            try:
                self.proc.kill()
            except OSError:
                pass
        self.proc = None


class MCPManager:
    """按配置管理多个本地 MCP server；默认 disabled。"""

    def __init__(self, cfg: dict[str, Any] | None, root: Path) -> None:
        self.cfg = cfg or {}
        self.root = Path(root)
        self.servers: dict[str, _Server] = {}
        atexit.register(self.close)

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled", False))

    def available(self) -> list[str]:
        return sorted((self.cfg.get("servers") or {}).keys()) if self.enabled else []

    def call(self, server: str, tool: str, arguments: dict) -> str:
        if not self.enabled:
            raise MCPError("MCP 未启用（config.mcp.enabled=false）")
        spec = (self.cfg.get("servers") or {}).get(server)
        if not isinstance(spec, dict):
            raise MCPError(f"未配置的 MCP server: {server}")
        client = self.servers.get(server)
        if client is None:
            client = _Server(server, spec, self.root,
                             timeout=int(self.cfg.get("timeout_seconds", 30)))
            self.servers[server] = client
        return client.call(tool, arguments)

    def close(self) -> None:
        for client in list(self.servers.values()):
            client.close()
        self.servers.clear()
