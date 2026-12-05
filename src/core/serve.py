"""本地实时日志面板（P3 · --serve）。

只依赖标准库 http.server：不改 Ralph 循环、不引前端构建链。
任务在另一个终端跑，浏览器打开 `http://127.0.0.1:8765` 即可边跑边看
最新的 `.agent_logs/*.jsonl`。

为什么不做完整 Web UI：端口、并发、浏览器缓存都是新的复杂度；
这里只做“看轨迹”这一件事，复用现成 logger 数据。
"""
from __future__ import annotations

import html
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PAGE = """<!DOCTYPE html>
<html lang="zh-CN"><meta charset="utf-8">
<title>Forgehand · 实时日志</title>
<style>
 body{font:14px/1.55 -apple-system,"Microsoft YaHei",sans-serif;margin:24px;background:#0f1115;color:#e5e7eb}
 h1{font-size:20px;margin:0 0 4px}
 .meta{color:#9ca3af;font-size:12px;margin-bottom:16px}
 table{border-collapse:collapse;width:100%}
 th{text-align:left;color:#9ca3af;font-size:12px;padding:6px 8px;border-bottom:1px solid #2b303b}
 td{padding:6px 8px;border-bottom:1px solid #1d222b;vertical-align:top}
 .ts{width:70px;color:#6b7280;font-variant-numeric:tabular-nums}
 .lv{width:52px;font-weight:700}
 .st{width:100px;color:#9ca3af}
 .tk{width:160px;color:#9ca3af}
 .msg{white-space:pre-wrap}
</style>
<h1>Forgehand · 实时日志</h1>
<div class="meta">每 1 秒刷新 · <span id="status">连接中…</span></div>
<table><thead><tr><th>时间</th><th>级别</th><th>阶段</th><th>任务 / 角色</th><th>内容</th></tr></thead>
<tbody id="rows"></tbody></table>
<script>
const color={INFO:'#60a5fa',WARN:'#f59e0b',ERROR:'#f87171',DEBUG:'#9ca3af'};
let last=0;
function esc(s){return String(s??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}
async function tick(){
  try{
    const r=await fetch('/api/events?after='+last,{cache:'no-store'});
    const data=await r.json();
    for(const e of data.events){
      last=Math.max(last,e.ts||0);
      const tr=document.createElement('tr');
      tr.innerHTML=`<td class="ts">${esc(e.time)}</td>`+
        `<td class="lv" style="color:${color[e.level]||'#e5e7eb'}">${esc(e.level)}</td>`+
        `<td class="st">${esc(e.stage)}</td>`+
        `<td class="tk">${esc(e.task_id)}${e.role?' · '+esc(e.role):''}</td>`+
        `<td class="msg">${esc(e.message)}</td>`;
      document.getElementById('rows').appendChild(tr);
    }
    if(data.events.length){window.scrollTo(0,document.body.scrollHeight);}
    document.getElementById('status').textContent='已连接 · '+new Date().toLocaleTimeString();
  }catch(err){document.getElementById('status').textContent='断开：'+err;}
}
setInterval(tick,1000); tick();
</script></html>"""


def latest_log(directory: Path) -> Path | None:
    """取目录里最新的 jsonl；没有就返回 None。"""
    files = sorted(Path(directory).glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def load_events(path: Path | None, after: float = 0.0,
                limit: int = 300) -> list[dict[str, Any]]:
    """读取 jsonl 中 ts > after 的事件；坏行跳过，不炸面板。"""
    if path is None or not Path(path).is_file():
        return []
    events: list[dict[str, Any]] = []
    try:
        for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict) or float(item.get("ts", 0)) <= after:
                continue
            events.append(item)
    except OSError:
        return []
    return events[-limit:]


class _Handler(BaseHTTPRequestHandler):
    log_dir: Path

    def do_GET(self) -> None:      # noqa: N802 —— BaseHTTPRequestHandler 约定
        if self.path.startswith("/api/events"):
            after = 0.0
            if "after=" in self.path:
                try:
                    after = float(self.path.split("after=", 1)[1].split("&", 1)[0])
                except ValueError:
                    after = 0.0
            data = load_events(latest_log(self.log_dir), after=after)
            body = json.dumps({"events": data}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        """不要每个请求都刷终端。"""
        return


def start_server(log_dir: Path, host: str = "127.0.0.1",
                 port: int = 8765) -> tuple[ThreadingHTTPServer, threading.Thread]:
    """启动后台 HTTP server；端口被占时自动往后找。"""
    handler = type("ForgehandLogHandler", (_Handler,), {"log_dir": Path(log_dir)})
    last_error: OSError | None = None
    for candidate in range(port, port + 20):
        try:
            server = ThreadingHTTPServer((host, candidate), handler)
        except OSError as exc:
            last_error = exc
            continue
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread
    raise OSError(f"端口 {port}-{port + 19} 都被占用") from last_error


def render_snippet() -> str:
    """给测试/文档用：首页的最小标识。"""
    return html.escape("Forgehand · 实时日志")
