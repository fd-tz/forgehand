"""配置与 Key 存取的测试。"""
import json
import os

import pytest

from src.core import config as cfgmod


def test_load_config_fills_defaults(tmp_path):
    """配置文件缺失时必须退回默认值，而不是抛异常。"""
    cfg = cfgmod.load_config(tmp_path / "nope.json")
    # 引用默认值而非硬编码：数值会随实测调整，硬编码每次都要跟着改
    assert cfg["budget"]["per_task_tokens"] == cfgmod.DEFAULT_CONFIG["budget"]["per_task_tokens"]
    assert cfg["sandbox"]["max_processes"] == 64


def test_load_config_merges_nested(tmp_path):
    """嵌套配置逐层合并，未被覆盖的项保留默认值。"""
    target = tmp_path / "config.json"
    target.write_text(json.dumps({"budget": {"max_rounds": 12}}), encoding="utf-8")
    cfg = cfgmod.load_config(target)
    assert cfg["budget"]["max_rounds"] == 12
    assert cfg["budget"]["per_task_tokens"] == cfgmod.DEFAULT_CONFIG["budget"]["per_task_tokens"]  # 未覆盖项保留


def test_env_key_takes_priority(monkeypatch):
    """环境变量优先，便于 CI 与本地测试不污染钥匙串。"""
    monkeypatch.setenv("AGENTFORGE_DEEPSEEK_KEY", "sk-from-env")
    monkeypatch.setattr(cfgmod, "FALLBACK_KEY_FILE", cfgmod.FALLBACK_KEY_FILE)
    assert cfgmod.get_api_key() == "sk-from-env"


def test_file_key_roundtrip(tmp_path, monkeypatch):
    """没有 keyring 时降级到文件，并尽量收紧权限。

    权限断言分平台：POSIX 上 chmod 0o600 真实生效，可以严格断言；
    Windows 上 chmod 只影响"只读"标志位，真正的保护靠 ACL 与用户目录权限，
    所以这里只断言"不是只读"（否则后续写入会失败）+ 文件确实存在。
    """
    monkeypatch.setattr(cfgmod, "keyring", None)
    monkeypatch.setattr(cfgmod, "FALLBACK_KEY_FILE", tmp_path / ".key_store")
    monkeypatch.delenv("AGENTFORGE_DEEPSEEK_KEY", raising=False)

    assert cfgmod.set_api_key("sk-test-123") == "file"
    assert cfgmod.get_api_key() == "sk-test-123"

    key_file = tmp_path / ".key_store"
    assert key_file.is_file()
    mode = os.stat(key_file).st_mode
    if os.name == "posix":
        assert oct(mode)[-3:] == "600", f"POSIX 上 Key 文件必须是 0o600，实际 {oct(mode)[-3:]}"
    else:
        # Windows：chmod 不生效，只要求没被误设成只读（否则下次写入会失败）
        assert not (mode & 0o222) == 0, "Windows 上不该把 Key 文件设为只读"


def test_redact_removes_key():
    """Key 不得出现在日志或审计内容里。"""
    assert cfgmod.redact("Bearer sk-abc-secret", "sk-abc-secret") == "Bearer ***REDACTED***"


def test_missing_key_raises_clear_error(tmp_path, monkeypatch):
    """没有 Key 时应给出可执行的下一步，而不是空指针式报错。"""
    monkeypatch.setattr(cfgmod, "keyring", None)
    monkeypatch.setattr(cfgmod, "FALLBACK_KEY_FILE", tmp_path / "absent")
    monkeypatch.delenv("AGENTFORGE_DEEPSEEK_KEY", raising=False)
    with pytest.raises(RuntimeError, match="set-key"):
        cfgmod.get_api_key()
