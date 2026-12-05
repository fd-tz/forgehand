"""素材与图标读取：`/api/raw`、`/api/icon` 的实现。

从 webui.py 拆出来：这两件事只做"文件 → 字节 + content-type"，
与工作台状态机无关；放一起也让 webui.py 回到 800 行以内。
"""
from __future__ import annotations

from pathlib import Path

MAX_PREVIEW_BYTES = 2 * 1024 * 1024

# 只给预览用的少量二进制类型；其它一律拒绝，避免这个接口变成任意文件下载。
RAW_SUFFIXES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
    ".bmp": "image/bmp", ".ico": "image/x-icon",
}


def raw_file(project: Path, target: Path) -> tuple[bytes, str]:
    """素材预览：只读 assets 下的图片，限 2MB（调用方已做路径校验）。"""
    if not target.is_file():
        raise ValueError("文件不存在")
    content_type = RAW_SUFFIXES.get(target.suffix.lower())
    if not content_type:
        raise ValueError("只支持图片预览")
    if target.stat().st_size > MAX_PREVIEW_BYTES:
        raise ValueError("图片过大（>2MB），不在页面里预览")
    return target.read_bytes(), content_type


def static_file(root: Path, rel: str) -> tuple[bytes, str]:
    """编辑器静态资源（本地 CodeMirror，不走 CDN）。只放行 js/css。"""
    from ..core import runtime

    safe = str(rel or "").replace("\\", "/").lstrip("/")
    if not safe or ".." in safe.split("/"):
        raise ValueError("非法资源路径")
    suffix = Path(safe).suffix.lower()
    types = {".js": "application/javascript", ".css": "text/css"}
    if suffix not in types:
        raise ValueError("只允许 js / css")
    for base in (runtime.resource_path("src", "ui", "vendor"),
                 Path(root) / "src" / "ui" / "vendor",
                 runtime.app_root() / "src" / "ui" / "vendor"):
        target = Path(base) / safe
        try:
            if target.is_file():
                return target.read_bytes(), types[suffix]
        except OSError:
            continue
    raise ValueError("资源不存在")


def icon_bytes(root: Path) -> tuple[bytes, str]:
    """品牌图标：包里 → 项目根 → exe 根，按顺序找第一份 glyph.png。"""
    from ..core import runtime

    for candidate in (runtime.resource_path("src", "ui", "assets", "glyph.png"),
                      Path(root) / "src" / "ui" / "assets" / "glyph.png",
                      runtime.app_root() / "src" / "ui" / "assets" / "glyph.png"):
        try:
            if candidate.is_file():
                return candidate.read_bytes(), "image/png"
        except OSError:
            continue
    raise ValueError("图标资源缺失")


def hero_bytes(root: Path, variant: str = "") -> tuple[bytes, str]:
    """工作台主视觉图：包内 assets → 项目根 assets。"""
    from ..core import runtime
    for base in (runtime.resource_path("src", "ui", "assets"),
                 Path(root) / "src" / "ui" / "assets",
                 runtime.app_root() / "src" / "ui" / "assets"):
        name = {"light": "hero-light.png", "paper": "hero-paper.png"}.get(
            str(variant or "").lower(), "dashboard-hero.png")
        target = Path(base) / name
        try:
            if target.is_file():
                return target.read_bytes(), "image/png"
        except OSError:
            continue
    raise ValueError("主视觉图不存在")
