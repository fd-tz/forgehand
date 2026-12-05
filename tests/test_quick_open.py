# tests/test_quick_open.py
from pathlib import Path

import pytest

from src.harness.quick_open import (
    build_index,
    fuzzy_score,
    outline,
    quick_open,
)


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_fuzzy_score_matches_subsequence():
    assert fuzzy_score("src/harness/quick_open.py", "qo") >= 0
    assert fuzzy_score("src/harness/quick_open.py", "zzz") == -1


def test_fuzzy_score_prefers_consecutive_and_word_starts():
    a = fuzzy_score("src/harness/quick_open.py", "qo")
    b = fuzzy_score("src/harness/quick_open.py", "quop")
    c = fuzzy_score("src/harness/quick_open.py", "xyz")

    assert a >= 0
    assert b >= 0
    assert c == -1
    assert fuzzy_score("quick_open.py", "qo") > fuzzy_score("q_u_i_c_k_open.py", "qo")


def test_fuzzy_score_case_insensitive():
    assert fuzzy_score("QuickOpen.py", "qo") == fuzzy_score("quickopen.py", "QO")


def test_build_index_skips_directories(tmp_path: Path):
    write(tmp_path / "keep.txt", "ok")
    write(tmp_path / ".git" / "config", "x")
    write(tmp_path / ".venv" / "pyvenv.cfg", "x")
    write(tmp_path / "node_modules" / "pkg" / "index.js", "x")
    write(tmp_path / "__pycache__" / "bad.pyc", "x")
    write(tmp_path / "dist" / "app.js", "x")
    write(tmp_path / "build" / "app.js", "x")
    write(tmp_path / ".harness" / "cache", "x")
    write(tmp_path / ".agent_logs" / "log.txt", "x")
    write(tmp_path / ".pytest_cache" / "CACHEDIR.TAG", "x")
    write(tmp_path / ".ruff_cache" / "cache", "x")
    write(tmp_path / ".hidden" / "nope.txt", "x")

    files = build_index(tmp_path)

    assert files == ["keep.txt"]


def test_build_index_uses_posix_separators_and_relative_paths(tmp_path: Path):
    write(tmp_path / "a" / "b" / "c.txt", "ok")

    files = build_index(tmp_path)

    assert files == ["a/b/c.txt"]


def test_build_index_respects_max_files(tmp_path: Path):
    for i in range(10):
        write(tmp_path / f"f{i}.txt", "ok")

    files = build_index(tmp_path, max_files=4)

    assert len(files) == 4


def test_quick_open_empty_query_returns_files(tmp_path: Path):
    write(tmp_path / "alpha.txt", "ok")
    write(tmp_path / "beta.txt", "ok")

    results = quick_open(tmp_path, "")

    assert [item["path"] for item in results] == ["alpha.txt", "beta.txt"]
    assert all(item["score"] == 0 for item in results)


def test_quick_open_ranks_by_score(tmp_path: Path):
    write(tmp_path / "quick_open.py", "ok")
    write(tmp_path / "other.py", "ok")
    write(tmp_path / "src" / "query.py", "ok")

    results = quick_open(tmp_path, "qo")
    paths = [item["path"] for item in results]

    assert paths[0] == "quick_open.py"
    assert scores_are_descending(results)


def test_quick_open_limit(tmp_path: Path):
    for name in ["a.py", "b.py", "c.py"]:
        write(tmp_path / name, "ok")

    results = quick_open(tmp_path, "py", limit=2)

    assert len(results) == 2


def test_outline_python(tmp_path: Path):
    write(
        tmp_path / "sample.py",
        """
import os

class Outer:
    def method(self):
        def inner():
            pass

async def top():
    pass
""",
    )

    symbols = outline(tmp_path, "sample.py")

    assert symbols == [
        {"name": "Outer", "kind": "class", "line": 4, "column": 0, "level": 0},
        {"name": "method", "kind": "function", "line": 5, "column": 4, "level": 1},
        {"name": "inner", "kind": "function", "line": 6, "column": 8, "level": 2},
        {"name": "top", "kind": "function", "line": 9, "column": 0, "level": 0},
    ]


def test_outline_javascript(tmp_path: Path):
    write(
        tmp_path / "sample.js",
        """
export function hello() {}
class Person {}
const add = (a, b) => a + b;
""",
    )

    symbols = outline(tmp_path, "sample.js")

    assert symbols == [
        {"name": "hello", "kind": "function", "line": 2, "column": 0, "level": 0},
        {"name": "Person", "kind": "class", "line": 3, "column": 0, "level": 0},
        {"name": "add", "kind": "constant", "line": 4, "column": 0, "level": 0},
    ]


def test_outline_bad_python_returns_empty(tmp_path: Path):
    write(tmp_path / "broken.py", "def (: pass")

    assert outline(tmp_path, "broken.py") == []


def test_outline_missing_file_returns_empty(tmp_path: Path):
    assert outline(tmp_path, "missing.py") == []


def scores_are_descending(results: list[dict]) -> bool:
    return all(
        results[i]["score"] >= results[i + 1]["score"]
        for i in range(len(results) - 1)
    )


if __name__ == "__main__":
    pytest.main([__file__])
