"""运行上限：用户可调的工具步数 / token / 轮次 / 费用。"""
import json

import pytest

from src.core import config as cfgmod
from src.core.guard import BudgetGuard
from src.harness import limits_api
from src.harness.webui_page import PAGE


def test_defaults_expose_tool_steps_and_tokens():
    values = limits_api.current(json.loads(json.dumps(cfgmod.DEFAULT_CONFIG)))
    assert values["max_tool_steps"] == 12
    assert values["per_task_tokens"] == 150_000
    assert values["per_call_tokens"] == 8_000
    assert cfgmod.DEFAULT_CONFIG["budget"]["max_tool_steps"] == 12


def test_validate_clamps_and_rejects_garbage():
    cleaned = limits_api.validate({"max_tool_steps": 0, "per_task_tokens": 999999999})
    assert cleaned["max_tool_steps"] == 1
    assert cleaned["per_task_tokens"] == 20_000_000
    with pytest.raises(ValueError):
        limits_api.validate({"per_task_tokens": "abc"})
    with pytest.raises(ValueError):
        limits_api.validate({})


def test_save_writes_config_and_updates_memory(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"budget": {"per_task_tokens": 1000},
                                "model": {"model": "x"}}, ensure_ascii=False),
                    encoding="utf-8")
    config = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    saved = limits_api.save(config, {"max_tool_steps": 30,
                                      "per_task_tokens": 250000}, path)
    assert saved["max_tool_steps"] == 30
    assert config["budget"]["max_tool_steps"] == 30
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["budget"]["max_tool_steps"] == 30
    assert raw["budget"]["per_task_tokens"] == 250000
    assert raw["model"]["model"] == "x"          # 不覆盖别的段


def test_loop_reads_tool_step_limit_from_config(tmp_path):
    from src.harness.loop import RalphLoop

    conf = json.loads(json.dumps(cfgmod.DEFAULT_CONFIG))
    conf["budget"]["max_tool_steps"] = 5
    (tmp_path / "prompt.md").write_text("你是执行者。", encoding="utf-8")
    loop = RalphLoop(conf, tmp_path, "sk-test",
                     prompt_path=tmp_path / "prompt.md")
    assert loop.max_tool_steps == 5
    guard = BudgetGuard(**conf["budget"])
    assert guard.max_tool_steps == 5


def test_page_explains_limits():
    for anchor in ("运行上限", "limSteps", "limTask", "saveLimits",
                   "presetLimits", "token", "工具调用", "step_limit"):
        assert anchor in PAGE, anchor
