"""DSH 兼容层：只读发现 DSH skills 与插件清单。

不加载 Cordis、不执行 Node/JS；只读 Markdown skill 与 package.json，
把「能读懂什么」和「能不能运行」分开。真正的工具级执行仍走锻匠自己的链。
"""
from __future__ import annotations

import json
from pathlib import Path

MAX_SKILLS = 200
MAX_PLUGINS = 200


def _frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    meta: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip('"\'')
    return meta, text[end + 4:]


def _skill_dirs(root: Path) -> list[tuple[str, Path]]:
    home = Path.home()
    return [
        ("project-dsh", Path(root) / ".dsh" / "skills"),
        ("project-agents", Path(root) / ".agents" / "skills"),
        ("user-dsh", home / ".dsh" / "skills"),
        ("user-agents", home / ".agents" / "skills"),
    ]


def discover_skills(root: Path) -> list[dict]:
    found: list[dict] = []
    for source, base in _skill_dirs(root):
        if not base.is_dir():
            continue
        candidates: list[Path] = []
        candidates += sorted(base.glob("*/SKILL.md"))
        candidates += sorted(base.glob("*.md"))
        for path in candidates:
            if len(found) >= MAX_SKILLS:
                return found
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            meta, body = _frontmatter(text)
            name = str(meta.get("name") or (path.parent.name if path.name == "SKILL.md" else path.stem))
            description = str(meta.get("description") or "")
            found.append({
                "name": name,
                "description": description[:300],
                "when_to_use": str(meta.get("when-to-use") or meta.get("whenToUse") or "")[:300],
                "source": source,
                "path": str(path),
                "chars": len(body),
                "read_only": True,
            })
    return found


def _plugin_roots(root: Path) -> list[Path]:
    home = Path.home()
    return [Path(root) / ".dsh" / "plugins", home / ".dsh" / "plugins",
            Path(root) / ".dsh" / "extensions"]


def discover_plugins(root: Path) -> list[dict]:
    found: list[dict] = []
    for base in _plugin_roots(root):
        if not base.is_dir():
            continue
        for manifest in sorted(base.glob("*/package.json")):
            if len(found) >= MAX_PLUGINS:
                return found
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            keywords = data.get("keywords") or []
            dsh = data.get("dsh")
            is_dsh = bool(dsh) or "dsh-plugin" in keywords or str(data.get("name", "")).startswith("@deepseek-ai/dsh-")
            if not is_dsh:
                continue
            found.append({
                "name": str(data.get("name") or manifest.parent.name),
                "version": str(data.get("version") or ""),
                "description": str(data.get("description") or "")[:300],
                "has_dsh_field": bool(dsh),
                "path": str(manifest.parent),
                "runtime": "cordis-not-executed",
                "read_only": True,
            })
    return found


def scan(root: Path) -> dict:
    skills = discover_skills(root)
    plugins = discover_plugins(root)
    return {
        "runtime": "none",
        "note": "只读兼容：DSH skill 可读；Cordis 插件只登记，不在 Python 进程执行",
        "skills": skills,
        "plugins": plugins,
        "counts": {"skills": len(skills), "plugins": len(plugins)},
    }
