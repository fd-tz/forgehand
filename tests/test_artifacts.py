"""P3 素材校验：图 / GIF / OBJ 的生成即校验。"""
import struct

import pytest

from src.core import artifacts


def png_bytes(width=4, height=3):
    header = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR"
    return header + struct.pack(">II", width, height) + b"\x08\x02\x00\x00\x00"


def gif_bytes(width=8, height=6):
    return b"GIF89a" + struct.pack("<HH", width, height) + b"\x00" * 20


def test_check_png_reads_dimensions(tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(png_bytes(64, 32))
    info = artifacts.check_png(p)
    assert info.width == 64 and info.height == 32
    assert "64×32" in info.report()


def test_check_png_rejects_wrong_magic(tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(b"not a png")
    with pytest.raises(artifacts.ArtifactError, match="魔数"):
        artifacts.check_png(p)


def test_check_gif_reads_size_and_frames(tmp_path):
    p = tmp_path / "a.gif"
    p.write_bytes(gif_bytes(16, 9) + b",")
    info = artifacts.check_gif(p)
    assert (info.width, info.height) == (16, 9)
    assert info.frames >= 1


def test_check_obj_counts_vertices_and_faces(tmp_path):
    p = tmp_path / "a.obj"
    p.write_text("v 0 0 0\nv 1 0 0\nv 1 1 0\nf 1 2 3\n", encoding="utf-8")
    info = artifacts.check_obj(p)
    assert info.vertices == 3 and info.faces == 1


def test_check_obj_rejects_bad_index(tmp_path):
    p = tmp_path / "a.obj"
    p.write_text("v 0 0 0\nf 1 2 9\n", encoding="utf-8")
    with pytest.raises(artifacts.ArtifactError, match="不存在的顶点"):
        artifacts.check_obj(p)


def test_unknown_format_is_refused(tmp_path):
    p = tmp_path / "a.bin"
    p.write_bytes(b"x")
    with pytest.raises(artifacts.ArtifactError, match="暂不支持"):
        artifacts.check_artifact(p)
