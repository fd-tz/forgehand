"""插件 ZIP 安全导入：临时解压、防穿越、防软链、防炸弹、manifest 校验。"""
from __future__ import annotations

import json
import re
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

MAX_TOTAL = 50 * 1024 * 1024
MAX_FILES = 2000
CHUNK = 8192
ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
PERMISSIONS = frozenset({"network", "file_write", "execute_command"})


def _reject(message: str) -> None:
    raise ValueError(message)


def _check_name(name: str) -> PurePosixPath:
    raw = str(name or "")
    if not raw:
        _reject("ZIP 里有空文件名")
    if "\\" in raw:
        _reject(f"拒绝反斜杠路径：{raw}")
    path = PurePosixPath(raw)
    if path.is_absolute() or raw.startswith("/"):
        _reject(f"拒绝绝对路径：{raw}")
    if ".." in path.parts:
        _reject(f"拒绝路径穿越：{raw}")
    return path


def _check_symlink(info: zipfile.ZipInfo) -> None:
    mode = (info.external_attr >> 16) & 0xFFFF
    if mode and stat.S_ISLNK(mode):
        _reject(f"拒绝软链接：{info.filename}")


def safe_extract_zip(zip_path: Path, temp_dir: Path,
                     max_total_bytes: int = MAX_TOTAL,
                     max_files: int = MAX_FILES) -> list[str]:
    """把 ZIP 解压到 temp_dir；任何可疑内容抛 ValueError 并清空 temp_dir。"""
    zip_path = Path(zip_path)
    temp_dir = Path(temp_dir)
    if not zip_path.is_file():
        _reject(f"ZIP 不存在：{zip_path}")
    temp_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[str] = []
    total = 0
    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = zf.infolist()
            if len(infos) > max_files:
                _reject(f"文件数量超出上限 {max_files}")
            for info in infos:
                _check_name(info.filename)
                _check_symlink(info)
                if info.flag_bits & 0x1:
                    _reject(f"拒绝加密 ZIP：{info.filename}")
                if info.is_dir():
                    continue
                if info.file_size > max_total_bytes:
                    _reject(f"解压总字节超出上限 {max_total_bytes}")
                target = (temp_dir / info.filename).resolve()
                root = temp_dir.resolve()
                if target != root and root not in target.parents:
                    _reject(f"拒绝跳出临时目录：{info.filename}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, target.open("wb") as dst:
                    while True:
                        chunk = src.read(CHUNK)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > max_total_bytes:
                            _reject(f"解压总字节超出上限 {max_total_bytes}")
                        dst.write(chunk)
                extracted.append(info.filename.replace("\\", "/"))
        return extracted
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def inspect_manifest(temp_dir: Path) -> dict:
    """读取并校验 manifest.json；不执行任何插件代码。"""
    path = Path(temp_dir) / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _reject("缺少 manifest.json")
    except (OSError, ValueError) as exc:
        _reject(f"manifest.json 解析失败：{exc}")
    if not isinstance(data, dict):
        _reject("manifest.json 必须是对象")
    for field in ("id", "name", "version", "entry_point"):
        if not str(data.get(field) or "").strip():
            _reject(f"缺少必需字段：{field}")
    if not ID_RE.fullmatch(str(data["id"])):
        _reject("id 只允许字母数字点下划线连字符，长度 1-100")
    entry = _check_name(str(data["entry_point"]))
    if entry.parts and entry.parts[0] in ("..",):
        _reject("entry_point 不能越界")
    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict):
        _reject("permissions 必须是对象")
    for key, value in permissions.items():
        if key not in PERMISSIONS:
            _reject(f"未知权限：{key}")
        if key == "file_write":
            if value not in (False, "", None) and not isinstance(value, str):
                _reject("file_write 必须是字符串白名单路径")
        elif not isinstance(value, bool):
            _reject(f"权限 {key} 必须是布尔值")
    return data
