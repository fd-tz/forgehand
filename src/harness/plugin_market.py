"""插件市场：签名索引 + 多源 fallback + 24 小时缓存 + ZIP 校验安装。

索引文件 `plugins_market.json` 与 `plugins_market.sig`（base64）必须一起发布；
签名对象是 JSON 原始字节。插件 ZIP 下载后校验索引里的 SHA256，再走
plugin_manager.inspect() 的包内签名与权限检查。
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from ..core import runtime, web
from . import plugin_manager, plugin_signature

DEFAULT_URLS = (
    "https://raw.githubusercontent.com/fd-tz/forgehand/main/plugins_market.json",
    "https://cdn.jsdelivr.net/gh/fd-tz/forgehand@main/plugins_market.json",
    "https://gitee.com/fd-tz/forgehand/raw/main/plugins_market.json",
)
MAX_INDEX = 2 * 1024 * 1024
MAX_ZIP = 50 * 1024 * 1024
TTL = 24 * 3600


def _cfg(config: dict) -> dict:
    return dict(config.get("plugin_market") or {})


def _cache(root: Path) -> Path:
    return Path(root) / ".harness" / "plugin_market_cache.json"


def _urls(config: dict) -> list[str]:
    raw = _cfg(config).get("urls")
    if isinstance(raw, list):
        return [str(x) for x in raw if str(x).startswith("https://")]
    return list(DEFAULT_URLS)


def _get(url: str, limit: int) -> bytes:
    web.validate_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "Forgehand-market/1"})
    with urllib.request.urlopen(req, timeout=4) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("市场文件过大")
    return data


def _decode_sig(raw: bytes) -> bytes:
    text = raw.decode("ascii", "ignore").strip()
    try:
        return base64.b64decode(text, validate=True)
    except Exception:
        return raw


def _verify(raw: bytes, sig: bytes) -> dict:
    plugin_signature.verify_data(raw, _decode_sig(sig))
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("市场索引 schema 不支持")
    items = data.get("plugins")
    if not isinstance(items, list):
        raise ValueError("市场索引缺少 plugins")
    clean = []
    for item in items:
        if not isinstance(item, dict):
            continue
        plugin_id = str(item.get("id") or "")
        if not plugin_id or "/" in plugin_id or "\\" in plugin_id or plugin_id in (".", ".."):
            continue
        digest = str(item.get("sha256") or "").lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            continue
        if not str(item.get("download") or "").startswith("https://"):
            continue
        clean.append(dict(item))
    return {**data, "plugins": clean}


def load(root: Path, config: dict, force: bool = False) -> dict[str, Any]:
    """读取并验签市场索引；优先新鲜缓存，再远端，最后本地文件。"""
    cache = _cache(root)
    if not force and cache.is_file():
        try:
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if time.time() - float(cached.get("fetched_at", 0)) < TTL:
                items = _verify(cached["raw"].encode("utf-8"),
                                cached["sig"].encode("ascii"))
                return {**items, "source": cached.get("source", "cache"), "cached": True}
        except (OSError, ValueError, KeyError, TypeError):
            pass
    local = Path(root) / "plugins_market.json"
    if not local.is_file():
        try:
            local = runtime.resource_path("plugins_market.json")
        except Exception:
            local = Path(root) / "plugins_market.json"
    if local.is_file() and not force:
        try:
            raw = local.read_bytes()
            sig = local.with_suffix(".sig").read_bytes()
            index = _verify(raw, sig)
            return {**index, "source": "local", "cached": False}
        except Exception:  # noqa: BLE001
            pass
    errors = []
    for url in _urls(config):
        try:
            raw = _get(url, MAX_INDEX)
            sig = _get(url + ".sig", MAX_INDEX)
            index = _verify(raw, sig)
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"fetched_at": time.time(),
                                         "source": url,
                                         "raw": raw.decode("utf-8"),
                                         "sig": base64.b64encode(_decode_sig(sig)).decode("ascii")},
                                        ensure_ascii=False), encoding="utf-8")
            return {**index, "source": url, "cached": False}
        except Exception as exc:  # noqa: BLE001 —— 单个源失败继续 fallback
            errors.append(f"{url}: {type(exc).__name__}")
    return {"schema": 1, "plugins": [], "source": "", "cached": False,
            "error": "市场索引不可用；" + "；".join(errors[:3])}


def fetch(root: Path, config: dict, plugin_id: str) -> dict[str, Any]:
    """下载一个市场插件并走 inspect（不自动安装，仍需用户确认）。"""
    index = load(root, config)
    item = next((x for x in index.get("plugins", [])
                 if str(x.get("id")) == str(plugin_id)), None)
    if not item:
        raise ValueError("市场里没有这个插件")
    url = str(item["download"])
    # 离线/随包安装：优先用本地 plugins_market/packages/<id>.zip，避免市场源不可用时无法安装。
    local = Path(root) / "plugins_market" / "packages" / (str(plugin_id) + ".zip")
    if not local.is_file():
        try:
            local = runtime.resource_path("plugins_market", "packages", str(plugin_id) + ".zip")
        except Exception:
            local = Path(root) / "plugins_market" / "packages" / (str(plugin_id) + ".zip")
    raw = local.read_bytes() if local.is_file() else _get(url, MAX_ZIP)
    if hashlib.sha256(raw).hexdigest().lower() != str(item["sha256"]).lower():
        raise ValueError("插件 ZIP SHA256 不匹配")
    temp = Path(root) / ".harness" / "plugin_download"
    temp.mkdir(parents=True, exist_ok=True)
    path = temp / f"{uuid.uuid4().hex}.zip"
    path.write_bytes(raw)
    result = plugin_manager.inspect(root, str(path))
    try:
        path.unlink()
    except OSError:
        pass
    return {**result, "market": item}
