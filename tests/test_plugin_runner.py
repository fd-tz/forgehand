"""插件子进程环境清洗与 Token 注入。"""
from src.harness.plugin_runner import TOKEN_ENV, clean_env, spawn_plugin


def test_clean_env_has_no_user_key(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-secret")
    monkeypatch.setenv("FORGEHAND_DEEPSEEK_KEY", "sk-secret2")
    env = clean_env(tmp_path, "tok")
    assert "DEEPSEEK_API_KEY" not in env
    assert "FORGEHAND_DEEPSEEK_KEY" not in env
    assert env[TOKEN_ENV] == "tok"
    assert env["HOME"] == str(tmp_path)


def test_spawn_plugin_hello(tmp_path):
    plugin = tmp_path / "plugin"; plugin.mkdir()
    (plugin / "main.py").write_text(
        "import os; print('HELLO ' + os.environ.get('FORGEHAND_PLUGIN_TOKEN',''))",
        encoding="utf-8")
    data = tmp_path / "data"
    proc, token = spawn_plugin(plugin, "main.py", data)
    try:
        line = proc.stdout.readline().strip()
        assert line == f"HELLO {token}"
        assert proc.poll() is None or proc.returncode == 0
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_reject_entry_outside(tmp_path):
    plugin = tmp_path / "plugin"; plugin.mkdir()
    outside = tmp_path / "outside.py"; outside.write_text("print(1)", encoding="utf-8")
    try:
        spawn_plugin(plugin, "../outside.py", tmp_path / "data")
    except ValueError as exc:
        assert "越界" in str(exc)
    else:
        raise AssertionError("must reject")
