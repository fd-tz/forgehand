"""DeepSeek 锻炉余额：读账户余额 + 本地任务 token/剩余。

余额来自官方 /user/balance（只读，密钥不落盘）；今日已用按余额下降观测。
"""
from __future__ import annotations

import json
import time
import urllib.request
from datetime import date
from pathlib import Path

BALANCE_URL = "https://api.deepseek.com/user/balance"
_CACHE: dict[str, tuple[float, dict]] = {}


def fetch(api_key: str, timeout: int = 15) -> dict:
    if not api_key:
        raise ValueError("未配置 API Key")
    req = urllib.request.Request(BALANCE_URL,
                                 headers={"Authorization": f"Bearer {api_key}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    infos = data.get("balance_infos") or []
    if not infos:
        raise ValueError("余额接口没有返回 balance_infos")
    info = infos[0]
    return {"total": float(info.get("total_balance", 0) or 0),
            "granted": float(info.get("granted_balance", 0) or 0),
            "topped_up": float(info.get("topped_up_balance", 0) or 0),
            "currency": str(info.get("currency", "CNY"))}


def observe(root: Path, current: float) -> float:
    """返回今日已用（元）；余额上涨视为充值，不冲掉已观测消费。"""
    path = Path(root) / ".harness" / "balance.json"
    today = date.today().isoformat()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    if data.get("day") != today:
        data = {"day": today, "opening": current, "used": 0.0}
    else:
        opening = float(data.get("opening", current))
        used = max(float(data.get("used", 0)), opening - current)
        data["used"] = round(max(0.0, used), 8)
        if current > opening:          # 充值/赠金：基线抬高，已用保留
            data["opening"] = current
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return float(data.get("used", 0))


def status(server, task_id: str = "") -> dict:
    root = Path(server.root)
    cache_key = str(root.resolve())
    now = time.time()
    cached = _CACHE.get(cache_key)
    try:
        if cached and now - cached[0] < 60:
            info = cached[1]
        else:
            from ..core import config as cfgmod
            info = fetch(cfgmod.get_api_key())
            _CACHE[cache_key] = (now, info)
        today_used = observe(root, info["total"])
        error = ""
    except Exception as exc:
        info = {"total": 0.0, "granted": 0.0, "topped_up": 0.0, "currency": "CNY"}
        today_used = 0.0
        error = str(exc)[:120]
    task = None
    if task_id:
        try:
            task = server.store.get(str(task_id))
        except Exception:
            task = None
    limit = int(server.config.get("budget", {}).get("per_task_tokens", 0) or 0)
    used = int(getattr(task, "spent_tokens", 0) or 0) if task else 0
    return {"ok": not error, "error": error, "balance": info,
            "today_used": round(today_used, 4),
            "task_id": getattr(task, "id", ""), "task_tokens": used,
            "task_limit": limit, "task_remaining": max(0, limit - used)}
