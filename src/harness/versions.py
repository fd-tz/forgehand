"""当前版 / 版本历史 / 一键回滚（CHG-27 连续写闭环的剩余主体）。

每次**有效写入**后，把落盘内容存进 `.harness/versions/<任务>/`：
- 每版一个目录，含 `meta.json`（文件表 + 时间 + 轮次）与文件副本；
- 默认保留最近 30 版，超出删最旧；
- 回滚 = 把指定版本的文件复制回任务工作区（不碰 `.harness` 之外的其他文件）。
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

MAX_VERSIONS = 30
BASELINE = "_baseline"


def _root(root: Path, task_id: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in task_id)[:80]
    return Path(root) / ".harness" / "versions" / (safe or "task")


def _manifest(folder: Path) -> dict:
    try:
        return json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def record(root: Path, task_id: str, workspace: Path, rel: str) -> int:
    """把工作区里的 rel 当前内容存成一版；返回版本号（0=未记录）。"""
    safe_rel = str(rel or "").replace("\\", "/").lstrip("/")
    if not safe_rel or ".." in safe_rel.split("/"):
        return 0
    if Path(safe_rel).is_absolute() or (len(safe_rel) > 2 and safe_rel[1] == ":"):
        return 0
    source = Path(workspace) / safe_rel
    if not source.is_file():
        return 0
    base = _root(root, task_id)
    base.mkdir(parents=True, exist_ok=True)
    versions = sorted(int(p.name) for p in base.iterdir()
                      if p.is_dir() and p.name.isdigit())
    seq = (versions[-1] + 1) if versions else 1
    folder = base / f"{seq:04d}"
    target = folder / safe_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    manifest = _manifest(folder)
    files = dict(manifest.get("files") or {})
    files[safe_rel] = int(source.stat().st_size)
    (folder / "meta.json").write_text(json.dumps({
        "version": seq, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "task_id": task_id, "files": files,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    _prune(base)
    return seq


def _prune(base: Path) -> None:
    versions = sorted(int(p.name) for p in base.iterdir()
                      if p.is_dir() and p.name.isdigit())
    for seq in versions[:-MAX_VERSIONS]:
        shutil.rmtree(base / f"{seq:04d}", ignore_errors=True)


def listing(root: Path, task_id: str) -> list[dict]:
    base = _root(root, task_id)
    if not base.is_dir():
        return []
    result = []
    for folder in sorted(base.iterdir(), reverse=True):
        if not folder.is_dir() or not folder.name.isdigit():
            continue
        data = _manifest(folder)
        result.append({
            "version": int(folder.name),
            "at": data.get("at", ""),
            "files": sorted((data.get("files") or {}).keys()),
        })
    return result


def rollback(root: Path, task_id: str, workspace: Path, version: int) -> list[str]:
    base = _root(root, task_id)
    folder = base / f"{int(version):04d}"
    if not folder.is_dir():
        raise ValueError(f"版本不存在: {version}")
    restored = []
    for path in folder.rglob("*"):
        if not path.is_file():
            continue
        # 只跳过版本根目录的元数据；工作区里的 src/manifest.json 必须能回滚。
        if path.parent == folder and path.name == "meta.json":
            continue
        rel = path.relative_to(folder).as_posix()
        target = Path(workspace) / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        restored.append(rel)
    if not restored:
        raise ValueError("该版本没有可回滚文件")
    return sorted(restored)


def _baseline_dir(root: Path, task_id: str) -> Path:
    return _root(root, task_id) / BASELINE


def capture_baseline(root: Path, task_id: str, workspace: Path, rel: str) -> None:
    """第一次改文件前保存原始内容；不改内部状态，失败由调用方吞掉。"""
    safe_rel = str(rel or "").replace("\\", "/").lstrip("/")
    if not safe_rel or ".." in safe_rel.split("/"):
        return
    target = _baseline_dir(root, task_id) / safe_rel
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    source = Path(workspace) / safe_rel
    if source.is_file():
        shutil.copy2(source, target)
    else:
        target.write_bytes(b"")       # 新文件：基线为空


def diff_task(root: Path, task_id: str, workspace: Path) -> list[dict]:
    """返回该任务改动文件的 unified diff；新文件/删除也能显示。"""
    import difflib
    base = _baseline_dir(root, task_id)
    if not base.is_dir():
        return []
    results = []
    for old_path in sorted(base.rglob("*")):
        if not old_path.is_file():
            continue
        rel = old_path.relative_to(base).as_posix()
        new_path = Path(workspace) / rel
        old = old_path.read_text(encoding="utf-8", errors="replace")
        new = new_path.read_text(encoding="utf-8", errors="replace") if new_path.is_file() else ""
        if old == new:
            continue
        if not old:
            status = "added"
        elif not new_path.is_file():
            status = "deleted"
        else:
            status = "modified"
        diff = list(difflib.unified_diff(
            old.splitlines(), new.splitlines(),
            fromfile=f"a/{rel}", tofile=f"b/{rel}", lineterm=""))
        results.append({"path": rel, "status": status, "diff": "\n".join(diff)})
    return results


def rollback_baseline(root: Path, task_id: str, workspace: Path) -> list[str]:
    """拒绝本次改动：把基线复制回工作区，返回恢复的文件。"""
    base = _baseline_dir(root, task_id)
    if not base.is_dir():
        raise ValueError("没有基线可回滚")
    restored = []
    for old_path in sorted(base.rglob("*")):
        if not old_path.is_file():
            continue
        rel = old_path.relative_to(base).as_posix()
        target = Path(workspace) / rel
        if old_path.stat().st_size == 0:
            if target.exists():
                target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old_path, target)
        restored.append(rel)
    if not restored:
        raise ValueError("基线为空")
    return restored
