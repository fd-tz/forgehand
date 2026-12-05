"""R84: 验收子进程不得继承模型凭据。"""
from __future__ import annotations

import sys

from src.core import sandbox


def test_safe_env_strips_model_keys(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "secret-deepseek")
    monkeypatch.setenv("OPENAI_API_KEY", "secret-openai")
    monkeypatch.setenv("FH_TEST_TOKEN", "secret-token")
    env = sandbox._safe_env(None)
    assert "secret-deepseek" not in env.values()
    assert "secret-openai" not in env.values()
    assert "secret-token" not in env.values()
    assert "DEEPSEEK_API_KEY" not in env
    assert "OPENAI_API_KEY" not in env


def test_safe_env_keeps_explicit_non_secret(monkeypatch):
    monkeypatch.setenv("PATH", "C:/Windows/System32")
    env = sandbox._safe_env({"SDL_VIDEODRIVER": "dummy"})
    assert env["SDL_VIDEODRIVER"] == "dummy"
    assert env.get("PATH") == "C:/Windows/System32"


def test_safe_env_drops_secret_from_prefix(monkeypatch):
    env = sandbox._safe_env({
        "SDL_VIDEODRIVER": "dummy",
        "OPENAI_API_KEY": "secret",
        "GITHUB_TOKEN": "secret",
    })
    assert env["SDL_VIDEODRIVER"] == "dummy"
    assert "OPENAI_API_KEY" not in env
    assert "GITHUB_TOKEN" not in env


def test_run_command_does_not_leak_secret(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "secret-in-parent")
    code = "import os; print(os.getenv('DEEPSEEK_API_KEY', ''))"
    result = sandbox.run_command([sys.executable, "-c", code], tmp_path)
    assert result.returncode == 0
    assert "secret-in-parent" not in result.stdout
