"""工具结果缓存与外置。

关键修正（v2.1 · A2）：缓存键必须包含依赖文件的内容指纹（mtime_ns + size），
只用 git HEAD 会导致"改了文件但未 commit"时命中旧缓存 —— 那是静默的错误结论，不是性能问题。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Externalized:
    """外置结果：历史里只放摘要与路径，不放全文。"""
    summary: str
    path: str
    original_chars: int
    truncated: bool


def file_fingerprint(path: Path) -> str:
    """单个文件的内容指纹：mtime_ns + size（不读全文，够快且足够敏感）。"""
    try:
        st = os.stat(path)
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return "missing"


def deps_fingerprint(deps: list[Path]) -> str:
    """多个依赖文件的联合指纹。"""
    h = hashlib.md5()
    for p in sorted(Path(d) for d in deps):
        h.update(f"{p}:{file_fingerprint(p)}".encode())
    return h.hexdigest()[:16]


def git_head(workspace: Path) -> str:
    """git HEAD 仅作全局一致性兜底，不作为唯一失效依据。"""
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(workspace),
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "no-head"
    except Exception:
        return "no-git"


def cache_key(tool: str, args: dict, deps: list[Path], workspace: Path | None = None) -> str:
    """缓存键 = 工具名 + 参数 + 内容指纹 + HEAD 兜底。"""
    body = deps_fingerprint(deps)
    head = git_head(workspace) if workspace else "none"
    payload = f"{tool}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}:{body}:{head}"
    return hashlib.md5(payload.encode()).hexdigest()


class ResultCache:
    """极简文件缓存 + 外置目录。配额超限时按 mtime 做 LRU 清理。"""

    def __init__(self, directory: Path, max_dir_mb: int = 200) -> None:
        self.dir = directory
        self.max_bytes = max_dir_mb * 1024 * 1024
        self.dir.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> str | None:
        target = self.dir / f"{key}.txt"
        if not target.is_file():
            return None
        return target.read_text(encoding="utf-8")

    def put(self, key: str, value: str) -> Path:
        self._enforce_quota()
        target = self.dir / f"{key}.txt"
        target.write_text(value, encoding="utf-8")
        return target

    def externalize(self, text: str, threshold: int = 2000, summary_chars: int = 300) -> Externalized:
        """超过阈值就落盘，返回摘要 + 路径。未超阈值也返回（不落盘）以便统一处理。"""
        if len(text) <= threshold:
            return Externalized(text, "", len(text), False)

        key = hashlib.md5(f"{len(text)}:{time.time_ns()}".encode()).hexdigest()[:16]
        path = self.put(f"ext-{key}", text)
        summary = text[:summary_chars].replace("\n", " ")
        return Externalized(
            summary=f"{summary}…（共 {len(text)} 字，已外置）",
            path=str(path),
            original_chars=len(text),
            truncated=True,
        )

    def _enforce_quota(self) -> None:
        """目录总量超限时，按修改时间从旧到新删除，直到低于配额。"""
        files = [(p, p.stat().st_mtime, p.stat().st_size) for p in self.dir.glob("*.txt")]
        total = sum(size for _, _, size in files)
        if total <= self.max_bytes:
            return
        for path, _, size in sorted(files, key=lambda x: x[1]):
            if total <= self.max_bytes:
                break
            path.unlink(missing_ok=True)
            total -= size

    # ---------- 外置索引（CHG-18） ----------
    # 清缓存与"续跑别再重读"是互相依赖的：清掉副本、**留着索引**，
    # 续跑才能按内容哈希逐条作废过期的"无需重读"引导。
    # 索引只记 路径 + 内容哈希 + 字符数，不存正文。

    @property
    def index_path(self) -> Path:
        return self.dir / "ext_index.json"

    def _read_index(self) -> dict:
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_index(self, data: dict) -> None:
        try:
            temp = self.index_path.with_suffix(".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                            encoding="utf-8")
            temp.replace(self.index_path)
        except OSError:
            pass          # 索引写不进去只是没法优化，不能让工具调用失败

    def index_add(self, task_id: str, name: str, text: str) -> None:
        """登记一个外置副本：按 task_id 分组，记得是路径 + 哈希 + 大小。"""
        if not task_id or not name:
            return
        data = self._read_index()
        bucket = data.setdefault(task_id, {})
        bucket[name] = {
            "chars": len(text),
            "sha256": hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16],
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        self._write_index(data)

    def index_get(self, task_id: str) -> dict:
        """取某任务的外置索引（副本删掉后仍可用来比对指纹）。"""
        return dict(self._read_index().get(task_id) or {})

    def cleanup_task(self, task_id: str) -> int:
        """删掉本任务的外置副本，**保留索引**。返回删除个数。

        只删索引里登记过、且文件名仍是 ext-*.txt 的副本 ——
        用户自己放进 assets/ 的素材、以及别的任务的副本一律不碰。
        """
        if not task_id:
            return 0
        data = self._read_index()
        bucket = data.get(task_id) or {}
        removed = 0
        for name in list(bucket):
            if not name.startswith("ext-") or not name.endswith(".txt"):
                continue
            target = self.dir / name
            try:
                if target.is_file():
                    target.unlink()
                    removed += 1
            except OSError:
                continue
        if bucket:
            bucket["cleaned_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            data[task_id] = bucket
            self._write_index(data)
        return removed
