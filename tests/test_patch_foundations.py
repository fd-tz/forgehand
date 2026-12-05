"""补丁基础层：配置迁移、外置索引、命令表反向断言、语言档案。"""
import json

from src.core import cache as cachemod
from src.core import config as cfgmod
from src.core import holes, langprofile
from src.harness import verify as verifymod


# ---------------- CHG-07：老配置补齐默认项 ----------------

def test_migrate_fills_missing_keys_without_overwriting(tmp_path):
    target = tmp_path / "config.json"
    target.write_text(json.dumps({
        "budget": {"per_task_tokens": 50000},      # 旧值 → 需要升级
        "model": {"model": "my-own-model"},        # 用户改过的 → 保留
    }, ensure_ascii=False), encoding="utf-8")

    changed = cfgmod.upgrade_config(target)
    added = cfgmod.fill_missing_defaults(target)
    raw = json.loads(target.read_text(encoding="utf-8"))
    assert raw["budget"]["per_task_tokens"] == cfgmod.DEFAULT_CONFIG["budget"]["per_task_tokens"]
    assert raw["model"]["model"] == "my-own-model"
    # 新键被补进文件，而不是只在内存里生效
    assert raw["holes"]["ASSETS_WRITE"] is True
    assert raw["ui"]["desktop_notifications"] is True
    assert any("holes" in item for item in added)
    assert changed, "旧预算值没有被报告升级"


def test_example_config_matches_defaults():
    """CHG-06：--init 生成的就是这份，不能与代码默认值漂移。"""
    example = json.loads(cfgmod.EXAMPLE_PATH.read_text(encoding="utf-8"))

    def flat(data, prefix=""):
        out = {}
        for key, value in data.items():
            dotted = f"{prefix}{key}"
            if isinstance(value, dict):
                out.update(flat(value, dotted + "."))
            else:
                out[dotted] = value
        return out

    left, right = flat(example), flat(cfgmod.DEFAULT_CONFIG)
    assert set(right) - set(left) == set(), set(right) - set(left)
    assert left == right, {k: (left.get(k), right.get(k))
                           for k in set(left) | set(right) if left.get(k) != right.get(k)}


# ---------------- CHG-18：外置副本清理、索引保留 ----------------

def test_cache_cleanup_removes_copies_but_keeps_index(tmp_path):
    store = cachemod.ResultCache(tmp_path / ".agent_cache")
    path = store.put("ext-aaa111", "很长的正文")
    store.index_add("T-1", path.name, "很长的正文")
    other = store.put("ext-bbb222", "别的任务")
    store.index_add("T-2", other.name, "别的任务")

    removed = store.cleanup_task("T-1")
    assert removed == 1
    assert not path.exists()
    assert other.exists(), "不能顺手删掉别的任务的副本"
    index = store.index_get("T-1")
    assert "ext-aaa111.txt" in index
    assert index["ext-aaa111.txt"]["chars"] == len("很长的正文")
    assert len(index["ext-aaa111.txt"]["sha256"]) == 16


def test_cache_cleanup_leaves_user_assets_alone(tmp_path):
    store = cachemod.ResultCache(tmp_path / ".agent_cache")
    asset = store.dir / "snake.png"
    asset.write_bytes(b"png")
    store.cleanup_task("T-1")
    assert asset.exists()


# ---------------- CHG-27：剥前缀后的命令表反向断言 ----------------

def test_env_prefix_is_stripped_into_env():
    env, parts = verifymod.split_env(
        'SDL_VIDEODRIVER=dummy python -m pytest tests/ -q -k "not slow"')
    assert env == {"SDL_VIDEODRIVER": "dummy"}
    assert parts[0] == "python" and parts[-1] == "not slow"


def test_env_value_cannot_become_command_entry():
    """`VAR=python rm -rf ...` 必须被拒：环境变量值只进 env，不进 argv。"""
    env, parts = verifymod.split_env("VAR=python rm -rf /")
    assert env == {"VAR": "python"}
    problem = verifymod.check_program(parts, had_env=True)
    assert problem and "不在固定命令表" in problem


def test_plain_command_keeps_old_behaviour():
    _, parts = verifymod.split_env("definitely-not-a-command-xyz --x")
    assert verifymod.check_program(parts, had_env=False) is not None


def test_inline_python_is_detected():
    assert verifymod.is_inline_python(["python", "-c", "print(1)"])
    assert not verifymod.is_inline_python(["python", "-m", "pytest"])


# ---------------- v1.7：LanguageProfile ----------------

def test_language_profile_python_is_complete():
    profile = langprofile.get("python")
    assert profile.extensions == (".py",)
    assert "AssertionError" in profile.error_anchors
    assert profile.headless_env.get("SDL_VIDEODRIVER") == "dummy"
    assert "ASSETS_WRITE" in profile.holes
    assert langprofile.for_path("src/main.py") is profile
    assert langprofile.for_path("a.unknown") is None


def test_language_profiles_are_data_not_code():
    """加第二门语言只加一条数据 —— 这里验证注册表本身可枚举。"""
    table = langprofile.describe()
    assert table and table[0]["id"] == "python"


# ---------------- CHG-25 / 27：ENV_PREFIX 洞接线 ----------------

def test_env_prefix_hole_can_be_disabled():
    assert holes.enabled(holes.ENV_PREFIX, {}) is True
    assert holes.enabled(holes.ENV_PREFIX, {holes.ENV_PREFIX: False}) is False


# ---------------- CHG-14：工作台实时日志的段序列 ----------------

def test_webui_logs_expose_collapsed_segments(tmp_path):
    from src.harness.webui import UIServer

    logs = tmp_path / ".agent_logs"
    logs.mkdir()
    rows = [
        {"ts": 1.0, "level": "INFO", "stage": "tool_call", "message": "a",
         "task_id": "T-1", "data": {"kind": "READ"}},
        {"ts": 2.0, "level": "INFO", "stage": "tool_call", "message": "b",
         "task_id": "T-1", "data": {"kind": "READ"}},
        {"ts": 3.0, "level": "INFO", "stage": "tool_call", "message": "c",
         "task_id": "T-1", "data": {"kind": "WRITE"}},
    ]
    (logs / "20260101-000000.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows),
        encoding="utf-8")
    server = UIServer(tmp_path, cfgmod.load_config(), project=tmp_path, port=0)
    events = server.logs(after=0.0)
    summary = [e for e in events if e["stage"] == "segments"]
    assert summary and summary[0]["message"] == "G01 READ×2 → G02 WRITE×1"
