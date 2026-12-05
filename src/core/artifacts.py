"""素材产物校验（P3 / v1.3 I-6 的最小落地）。

原则：给模型的永远是路径，不是像素 / 字节 / base64；但“生成了文件”不等于
“文件是对的”。图 / 模型 / 视频都必须先过 validator，失败就打回重生成。

这里只实现零依赖的本地校验：
- PNG：魔数 + IHDR 宽高
- GIF：魔数 + 逻辑屏幕宽高 + 粗略帧计数
- OBJ：顶点 / 面存在，面索引不越界
- 其它格式交给后续插件，不假装能校验
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path


class ArtifactError(ValueError):
    """素材校验失败；调用方应打回重生成，而不是写入成果。"""


@dataclass
class ArtifactInfo:
    path: Path
    kind: str
    width: int = 0
    height: int = 0
    frames: int = 0
    vertices: int = 0
    faces: int = 0

    def report(self) -> str:
        bits = [f"{self.kind}: {self.path.name}"]
        if self.width and self.height:
            bits.append(f"{self.width}×{self.height}")
        if self.frames:
            bits.append(f"{self.frames} 帧")
        if self.vertices or self.faces:
            bits.append(f"{self.vertices} 顶点 / {self.faces} 面")
        return " · ".join(bits)


def check_png(path: Path) -> ArtifactInfo:
    data = Path(path).read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ArtifactError(f"不是合法 PNG（魔数错误）: {path}")
    if len(data) < 24 or data[12:16] != b"IHDR":
        raise ArtifactError(f"PNG 缺少 IHDR: {path}")
    width, height = struct.unpack(">II", data[16:24])
    if width <= 0 or height <= 0:
        raise ArtifactError(f"PNG 尺寸非法: {width}×{height}")
    return ArtifactInfo(Path(path), "PNG", width=width, height=height)


def check_gif(path: Path) -> ArtifactInfo:
    data = Path(path).read_bytes()
    if not data.startswith((b"GIF87a", b"GIF89a")):
        raise ArtifactError(f"不是合法 GIF（魔数错误）: {path}")
    if len(data) < 10:
        raise ArtifactError(f"GIF 头不完整: {path}")
    width, height = struct.unpack("<HH", data[6:10])
    if width <= 0 or height <= 0:
        raise ArtifactError(f"GIF 尺寸非法: {width}×{height}")
    # 粗略帧计数：图像描述符 0x2C；够用于“是不是真的多帧”的守门。
    frames = max(1, data.count(b"\x2c"))
    return ArtifactInfo(Path(path), "GIF", width=width, height=height,
                        frames=frames)


def check_obj(path: Path) -> ArtifactInfo:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    vertices = [line for line in text.splitlines() if line.startswith("v ")]
    faces = [line for line in text.splitlines() if line.startswith("f ")]
    if not faces:
        raise ArtifactError("OBJ 没有面，模型是空的")
    for face in faces:
        for token in face.split()[1:]:
            try:
                index = int(token.split("/")[0])
            except ValueError as exc:
                raise ArtifactError(f"OBJ 面索引非法: {token}") from exc
            if not 1 <= index <= len(vertices):
                raise ArtifactError(f"OBJ 面引用了不存在的顶点: {index}")
    return ArtifactInfo(Path(path), "OBJ", vertices=len(vertices),
                        faces=len(faces))


def check_artifact(path: Path) -> ArtifactInfo:
    """按扩展名分派；未知格式明确拒绝，不装作校验过。"""
    target = Path(path)
    if not target.is_file():
        raise ArtifactError(f"文件不存在: {target}")
    suffix = target.suffix.lower()
    if suffix == ".png":
        return check_png(target)
    if suffix in (".gif",):
        return check_gif(target)
    if suffix == ".obj":
        return check_obj(target)
    raise ArtifactError(f"暂不支持校验该格式: {suffix or '(无扩展名)'}")


def main(argv: list[str] | None = None) -> int:
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("用法: python -m src.core.artifacts <文件>")
        return 2
    try:
        info = check_artifact(Path(args[0]))
    except ArtifactError as exc:
        print(f"[FAIL] {exc}")
        return 1
    print(f"[OK] {info.report()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
