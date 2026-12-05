"""预算与外置取回的回归测试。

这几条都对应真实日志里发生过的问题，不是凭空想的守卫：
  1. 改 DEFAULT_CONFIG 对已有 config.json 无效（用户撞墙时报"上限 50000"，
     而代码默认早就是 500000，无论看代码还是文档都对不上）；
  2. 模型读到外置提示后去读 .agent_cache/ext-xxx.txt，却报"文件不存在"，
     白费一步还在历史里留下一条错误；
  3. run_tests 收到 "tests/x.py -q" 时把一个整体当路径传给 pytest，
     报"找不到文件"，而文件明明存在。
"""
import json

import pytest

from src.core import config as cfgmod
from src.core.cache import ResultCache
from src.core.tools import ToolContext, ToolError, execute_tool


# ==================== 1. 配置迁移 ====================

def test_upgrade_raises_stale_budget(tmp_path):
    """旧 config.json 里的旧值必须被升上来 —— 这正是用户撞墙的原因。"""
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({"budget": {"per_task_tokens": 50000}}),
                        encoding="utf-8")
    changed = cfgmod.upgrade_config(cfg_file)
    assert changed, "旧预算值没有被升级"
    assert "50000" in changed[0] and "150000" in changed[0]
    assert json.loads(cfg_file.read_text(encoding="utf-8"))[
        "budget"]["per_task_tokens"] == 150000


def test_upgrade_respects_bigger_user_value(tmp_path):
    """用户手动调大的要尊重 —— 那是他基于自己预算做的决定。"""
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps({"budget": {"per_task_tokens": 300000}}),
                        encoding="utf-8")
    assert cfgmod.upgrade_config(cfg_file) == []
    assert json.loads(cfg_file.read_text(encoding="utf-8"))[
        "budget"]["per_task_tokens"] == 300000


def test_upgrade_noop_without_file(tmp_path):
    assert cfgmod.upgrade_config(tmp_path / "nope.json") == []


def test_upgrade_keeps_other_keys(tmp_path):
    """升级只动目标字段，不能把用户别的配置冲掉。"""
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps(
        {"model": {"model": "deepseek-flash"},
         "budget": {"per_task_tokens": 50000, "max_rounds": 8}}), encoding="utf-8")
    cfgmod.upgrade_config(cfg_file)
    data = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert data["model"]["model"] == "deepseek-flash"
    assert data["budget"]["max_rounds"] == 8


def test_default_is_100k():
    assert cfgmod.DEFAULT_CONFIG["budget"]["per_task_tokens"] == 150000


# ==================== 2. 外置文件能取回 ====================

def make_ctx(tmp_path):
    cache = ResultCache(tmp_path / "cache", max_dir_mb=10)
    return ToolContext(workspace=tmp_path / "ws", role="single", cache=cache)


def test_read_back_externalized_file(tmp_path):
    """外置文件取回通道：系统写进 .agent_cache 的 ext-*.txt 必须读得到。

    外置文件在项目根，不在工作区 —— 之前直接按工作区解析，必然报
    "文件不存在"，模型白花一步还在历史里留下一条错误。
    v1.8 起主动读不再外置，但**被动结果**（run_tests / read_project）仍会，
    取回通道照旧要能用。
    """
    ctx = make_ctx(tmp_path)
    (ctx.workspace).mkdir(parents=True, exist_ok=True)
    payload = "x" * 5000
    (ctx.cache.dir / "ext-abc12345.txt").write_text(payload, encoding="utf-8")

    got = execute_tool("read_file", {"path": ".agent_cache/ext-abc12345.txt"}, ctx)
    assert "x" * 5000 in got  # CHG-27C: 首行版本锚点


def test_active_read_is_not_externalized(tmp_path):
    """v1.8 §4：主动点名要读的源文件直接给全文，不绕 ext 两跳。"""
    ctx = make_ctx(tmp_path)
    (ctx.workspace).mkdir(parents=True, exist_ok=True)
    (ctx.workspace / "big.py").write_text("x" * 5000, encoding="utf-8")

    out = execute_tool("read_file", {"path": "big.py"}, ctx)
    assert "已外置" not in out
    assert "x" * 5000 in out  # CHG-27C: 首行版本锚点
    assert not list(ctx.cache.dir.glob("ext-*.txt"))


def test_external_ref_does_not_open_arbitrary_cache_files(tmp_path):
    """只放开系统自己外置的 ext-*.txt，不是整个 .agent_cache。"""
    ctx = make_ctx(tmp_path)
    ctx.cache.dir.mkdir(parents=True, exist_ok=True)
    (ctx.cache.dir / "secret.txt").write_text("不该被读到", encoding="utf-8")
    from src.core.tools import _is_external_ref

    assert _is_external_ref(".agent_cache/secret.txt") is False
    assert _is_external_ref(".agent_cache/ext-abc.txt") is True
    with pytest.raises(ToolError):
        execute_tool("read_file", {"path": ".agent_cache/secret.txt"}, ctx)


def test_stale_external_ref_gives_clear_error(tmp_path):
    """外置文件被清理后要给明确错误，不是"文件不存在"。"""
    ctx = make_ctx(tmp_path)
    with pytest.raises(ToolError, match="外置文件已失效"):
        execute_tool("read_file", {"path": ".agent_cache/ext-gone.txt"}, ctx)


# ==================== 3. run_tests 目标清洗 ====================

def test_target_with_flags_is_split():
    """模型传 "tests/x.py -q" 时不能当成一个整体路径。"""
    from src.core.tools import _clean_test_target

    assert _clean_test_target("tests/test_x.py -q") == ["tests/test_x.py"]
    assert _clean_test_target("tests/") == ["tests/"]
    assert _clean_test_target("") == ["tests/"]


def test_target_strips_flag_only_input():
    """只剩 flag 时退回默认目录，不能传一个空列表给 pytest。"""
    from src.core.tools import _clean_test_target

    assert _clean_test_target("-q") == ["tests/"]


def test_target_injection_is_dropped():
    """借 target 注入 pytest 参数的口子要堵上。"""
    from src.core.tools import _clean_test_target

    cleaned = _clean_test_target("tests/ --co -p no:cacheprovider")
    assert all(not item.startswith("-") for item in cleaned)
