"""用 GitHub REST API 把本地仓库推成一次初始 commit，不依赖 git.exe。

用法：先把 fine-grained/classic PAT 保存到
  C:\\Users\\Lenovo\\.forgehand\\github_token.txt
然后运行：
  python C:\\Temp\\github_upload.py

Token 只需要 fd-tz/forgehand 的 Contents: Read and write。
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

import requests

ROOT = Path(r"C:\Users\Lenovo\Desktop\项目\锻匠工坊\锻匠 1.1.1")
TOKEN_FILE = Path.home() / ".forgehand" / "github_token.txt"
OWNER, REPO = "fd-tz", "forgehand"
API = "https://api.github.com"
SKIP_DIRS = {".git", ".harness", ".worktrees", ".agent_cache", ".agent_logs",
             ".pytest_cache", ".ruff_cache", "__pycache__", "build", "dist",
             "node_modules", ".venv", "venv"}
SKIP_FILES = {"config.json", "official_private_key.json",
              "forgehand_official_private_key.json"}
SKIP_SUFFIX = {".pyc", ".mp4", ".log"}


def headers() -> dict:
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit("token 文件为空")
    return {"Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "Forgehand-release"}


def api(method: str, path: str, h: dict, **kw):
    r = requests.request(method, API + path, headers=h, timeout=60, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:400]}")
    return r.json()


def files():
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.name in SKIP_FILES or path.suffix.lower() in SKIP_SUFFIX:
            continue
        if rel.as_posix().startswith("docs/评审材料/reference/"):
            continue
        yield rel.as_posix(), path


def main() -> int:
    if not TOKEN_FILE.is_file():
        raise SystemExit(f"缺少 token 文件: {TOKEN_FILE}")
    h = headers()
    # 确认仓库与默认分支
    repo = api("GET", f"/repos/{OWNER}/{REPO}", h)
    print("repo", repo["full_name"], "default", repo["default_branch"])
    try:
        ref = api("GET", f"/repos/{OWNER}/{REPO}/git/ref/heads/{repo['default_branch']}", h)
        parents = [ref["object"]["sha"]]
    except RuntimeError:
        # 空仓库不允许直接创建 blob；先用 Contents API 建一个占位 README，
        # 之后再用 Git Trees 一次性提交完整文件树（README 会被本地版本覆盖）。
        api("PUT", f"/repos/{OWNER}/{REPO}/contents/README.md", h,
            json={"message": "init", "branch": repo["default_branch"],
                  "content": base64.b64encode(b"# forgehand\n").decode()})
        ref = api("GET", f"/repos/{OWNER}/{REPO}/git/ref/heads/{repo['default_branch']}", h)
        parents = [ref["object"]["sha"]]

    tree = []
    count = 0
    for rel, path in files():
        raw = path.read_bytes()
        blob = api("POST", f"/repos/{OWNER}/{REPO}/git/blobs", h,
                   json={"content": base64.b64encode(raw).decode(),
                         "encoding": "base64"})
        tree.append({"path": rel, "mode": "100644", "type": "blob",
                     "sha": blob["sha"]})
        count += 1
        if count % 25 == 0:
            print("uploaded", count, rel)
    print("files", count)
    tree_obj = api("POST", f"/repos/{OWNER}/{REPO}/git/trees", h,
                   json={"tree": tree})
    commit = api("POST", f"/repos/{OWNER}/{REPO}/git/commits", h,
                 json={"message": "release: Forgehand v2.4.0",
                       "tree": tree_obj["sha"], "parents": parents})
    if parents:
        api("PATCH", f"/repos/{OWNER}/{REPO}/git/refs/heads/{repo['default_branch']}", h,
            json={"sha": commit["sha"], "force": False})
    else:
        api("POST", f"/repos/{OWNER}/{REPO}/git/refs", h,
            json={"ref": f"refs/heads/{repo['default_branch']}",
                  "sha": commit["sha"]})
    print("commit", commit["sha"])
    print("https://github.com/%s/%s" % (OWNER, REPO))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
