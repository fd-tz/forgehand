# tests/test_code_search.py
from pathlib import Path

from src.core.code_search import search, find_symbols


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_search_basic(tmp_path: Path):
    write(tmp_path / "a.py", "hello world\nfoo bar\n")
    write(tmp_path / "b.py", "FOO baz\n")

    res = search(tmp_path, "foo")
    assert res == [
        {"path": "a.py", "line": 2, "text": "foo bar"},
        {"path": "b.py", "line": 1, "text": "FOO baz"},
    ]


def test_search_empty_query(tmp_path: Path):
    write(tmp_path / "a.py", "hello")
    assert search(tmp_path, "") == []


def test_search_path_and_glob(tmp_path: Path):
    write(tmp_path / "pkg/a.py", "needle here\n")
    write(tmp_path / "pkg/b.txt", "needle here\n")
    write(tmp_path / "other/c.py", "needle here\n")

    res = search(tmp_path, "needle", path="pkg", glob="*.py")
    assert [r["path"] for r in res] == ["pkg/a.py"]


def test_search_skips_dirs_and_binary(tmp_path: Path):
    write(tmp_path / ".git/config", "needle\n")
    write(tmp_path / "__pycache__/x.py", "needle\n")
    write(tmp_path / "keep.py", "needle\n")
    (tmp_path / "bin.dat").write_bytes(b"\x00\x01needle")

    res = search(tmp_path, "needle")
    assert [r["path"] for r in res] == ["keep.py"]


def test_search_max_results_and_sort(tmp_path: Path):
    write(tmp_path / "b.py", "x\nneedle\n")
    write(tmp_path / "a.py", "needle\nneedle\n")

    res = search(tmp_path, "needle", max_results=2)
    assert res == [
        {"path": "a.py", "line": 1, "text": "needle"},
        {"path": "a.py", "line": 2, "text": "needle"},
    ]


def test_search_line_truncation(tmp_path: Path):
    long_line = "needle " + "x" * 300
    write(tmp_path / "a.py", long_line)

    res = search(tmp_path, "needle")
    assert len(res) == 1
    assert len(res[0]["text"]) == 240


def test_find_symbols(tmp_path: Path):
    write(
        tmp_path / "m.py",
        "def foo():\n    pass\n\nclass Bar:\n    pass\n",
    )
    write(
        tmp_path / "app.js",
        "function baz() {}\nconst qux = () => {};\n",
    )

    assert find_symbols(tmp_path, "foo") == [
        {"path": "m.py", "line": 1, "text": "def foo():"}
    ]

    assert find_symbols(tmp_path, "Bar") == [
        {"path": "m.py", "line": 4, "text": "class Bar:"}
    ]

    assert find_symbols(tmp_path, "qux") == [
        {"path": "app.js", "line": 2, "text": "const qux = () => {};"}
    ]


def test_find_symbols_max_results(tmp_path: Path):
    write(tmp_path / "a.py", "def x():\n    pass\n")
    write(tmp_path / "b.py", "def x():\n    pass\n")

    res = find_symbols(tmp_path, "x", max_results=1)
    assert len(res) == 1
    assert res[0]["path"] == "a.py"
