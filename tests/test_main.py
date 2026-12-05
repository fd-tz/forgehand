"""CLI 入口测试：--set-key 必须从 stdin 读，不接受命令行参数。"""
import io
import re
from pathlib import Path

import pytest

import src.main as mainmod
from src.core import config as cfgmod

ROOT = Path(__file__).resolve().parents[1]


def test_set_key_reads_from_stdin(tmp_path, monkeypatch, capsys):
    """回归：Key 从 stdin 读，且真的存进去。"""
    monkeypatch.setattr(cfgmod, "keyring", None)
    monkeypatch.setattr(cfgmod, "FALLBACK_KEY_FILE", tmp_path / ".key_store")
    monkeypatch.setattr("sys.stdin", io.StringIO("sk-from-stdin\n"))

    assert mainmod.cmd_set_key() == 0
    assert cfgmod.get_api_key() == "sk-from-stdin"
    assert "已保存" in capsys.readouterr().out


def test_set_key_accepts_no_argument(monkeypatch):
    """回归：--set-key 是开关型参数，不再吃命令行参数。

    命令行参数会被写进 shell history、也能被 ps 看到。
    """
    parser = mainmod.__dict__["argparse"].ArgumentParser()
    # 复现 main() 中的参数定义，避免重复构造整个 parser
    parser.add_argument("--set-key", action="store_true")
    args = parser.parse_args(["--set-key"])
    assert args.set_key is True

    with pytest.raises(SystemExit):
        parser.parse_args(["--set-key", "sk-leaked"])


def test_set_key_empty_stdin_fails(tmp_path, monkeypatch, capsys):
    """空输入要给出可执行的用法提示，而不是静默存一个空 Key。"""
    monkeypatch.setattr(cfgmod, "keyring", None)
    monkeypatch.setattr(cfgmod, "FALLBACK_KEY_FILE", tmp_path / ".key_store")
    monkeypatch.setattr("sys.stdin", io.StringIO("   \n"))

    assert mainmod.cmd_set_key() == 1
    out = capsys.readouterr().out
    assert "未读到 Key" in out and "--set-key" in out
    assert not (tmp_path / ".key_store").exists()


def test_read_key_strips_surrounding_whitespace(monkeypatch):
    """管道输入常带换行，必须 strip 后再存。"""
    monkeypatch.setattr("sys.stdin", io.StringIO("  sk-piped  \n\n"))
    assert mainmod.read_key_from_stdin() == "sk-piped"


def test_version_matches_pyproject():
    """版本号必须单一真源 —— 显示的版本就是 pyproject.toml 里的那个。

    上一轮我在 pyproject.toml 和 main.py 两处各改了一次 0.1.1。
    这种"同一事实写两遍"迟早会漂，而版本号对外可见，错了就是错的。
    """
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert match, "pyproject.toml 里找不到 version 字段"
    assert mainmod.get_version() == match.group(1)


def test_version_shown_by_cli_matches(monkeypatch, capsys):
    """--version 实际打印出来的版本，也必须和 pyproject 一致。"""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    expected = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE).group(1)

    monkeypatch.setattr("sys.argv", ["agentforge", "--version"])
    assert mainmod.main() == 0
    assert expected in capsys.readouterr().out


def test_ensure_harness_files_creates_missing(tmp_path, monkeypatch):
    """首次运行自动补 .harness；不再要求用户先跑 --init。"""
    monkeypatch.setattr(mainmod, "ROOT", tmp_path)
    created = mainmod._ensure_harness_files()
    harness = tmp_path / ".harness"
    assert (harness / "tasks.json").is_file()
    assert (harness / "lessons.md").is_file()
    assert (harness / "progress.md").is_file()
    assert created, "首次创建应返回说明，便于提示用户"
    # 再跑一次不应重复创建
    assert mainmod._ensure_harness_files() == []


def make_args(**overrides):
    """构造 Namespace，未指定的字段取默认值。"""
    defaults = dict(description=None, init=False, set_key=False,
                    status=False, run=False, all=False, version=False,
                    resume=None, pipeline=None, logs=False, cost=False)
    defaults.update(overrides)
    return mainmod.argparse.Namespace(**defaults)


def test_guard_rejects_key_as_argument(capsys):
    """回归：旧写法 `--set-key sk-xxx` 必须显式报错，不能静默忽略。

    改成开关型后 argparse 会把 sk-xxx 当成位置参数 description，
    若不拦，用户以为存进去了实际没有 —— 静默失败比报错危险。
    """
    error = mainmod.validate_args(make_args(set_key=True, description="sk-leaked"))
    assert error is not None and "不接受命令行参数" in error


def test_guard_blocks_set_key_with_run():
    """--set-key 与执行类参数混用也要拦住，避免语义不清。"""
    assert mainmod.validate_args(make_args(set_key=True, run=True)) is not None
    assert mainmod.validate_args(make_args(set_key=True, all=True)) is not None


def test_guard_passes_normal_usage():
    """正常用法不能被守卫误伤。"""
    assert mainmod.validate_args(make_args(set_key=True)) is None
    assert mainmod.validate_args(make_args(description="做一个贪吃蛇")) is None
    assert mainmod.validate_args(make_args(run=True)) is None
    assert mainmod.validate_args(make_args(init=True)) is None


def test_main_returns_error_code_on_guard_block(monkeypatch, capsys):
    """守卫触发时必须返回非零退出码，脚本才能感知。"""
    monkeypatch.setattr("sys.argv", ["agentforge", "--set-key", "sk-leaked"])
    assert mainmod.main() == 2
    assert "不接受命令行参数" in capsys.readouterr().out


def test_guard_rejects_pipeline_mixed_with_run():
    """--pipeline 与 --run 混用要明确报错，不能静默选一个执行。"""
    err = mainmod.validate_args(make_args(run=True, pipeline="T-1"))
    assert err and "--pipeline" in err


def test_guard_allows_pipeline_alone():
    err = mainmod.validate_args(make_args(pipeline="T-1"))
    assert err is None
