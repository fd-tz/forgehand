# P2 实现说明 · 场景化（Profile / Judge / 文字 lint / 工具插件）

在 `agent-forge 1.1.1` 副本上完成。原 `agent-forge 1.1.0` 未改动。

## 一、做了什么

| P2 要求 | 落地 |
|---|---|
| 新增 ResearchProfile / WritingProfile | `src/core/profile.py` 内置 `research` / `writing`，可被 `.harness/profiles/<name>.json` 覆盖 |
| LLM-as-a-Judge 验收器 | `src/core/judge.py`：一次调用、材料封顶、解析失败不放行 |
| 文字 lint（重复率 / 车轱辘话） | `src/core/textlint.py`：重复句 + 套话密度 |
| 工具注册表拆成核心 + 场景插件 | `src/core/tools.py`：`CORE_TOOL_NAMES` / `SCENARIO_TOOL_PLUGINS` / `tools_for_scenario()` |
| 场景随任务走 | `Task.profile` 落盘；子任务继承父任务场景 |
| 按场景验收 | `src/harness/verification.py`：命令 → lint → 评审，三层分派 |

额外修掉一个真实运行才暴露的接线缺口：

> 工具层此前只认静态 `WRITE_PERMISSION`，而 prompt 里写着写作场景可写 `docs/`。
> 结果写作任务在 `write_file` 被拒，评委随后正确地判“没有文档”。
> 现在 `ToolContext.allowed_write_paths` 从 profile 取，工具层与 prompt 口径一致。

## 二、三个场景

| | code | research | writing |
|---|---|---|---|
| prompt | `code_agent.md` | `research_agent.md` | `writing_agent.md` |
| 工具 | 读/写/改/测试 + 联网 | 只读 + 联网 | 读/写/改 |
| 可写 | `src/ tests/` | `docs/` | `docs/` |
| 验收 | pytest + ruff + ai-lint | 文字 lint + 评审 | 文字 lint + 评审 |
| 编排 | Planner → Coder → Tester → Reviewer | 单轮原子任务 | 单轮原子任务 |

文字场景没有命令可跑，所以 `_verify` 允许 `commands=[]`，前提是
`profile.verify_method == "llm_judge"` 或 acceptance 写了 `"judge": true`；
两者都没有时仍然判“没有验收标准”，不默认放行。

## 三、用法

```bash
# 写作任务
python -m src.main --profile writing "写一篇 800 字的产品介绍，保存到 docs/intro.md"

# 调研任务
python -m src.main --profile research "调研 2026 年本地优先 AI 工具，输出 docs/report.md"

# 已有任务：改 .harness/tasks.json 里的 "profile": "writing"
python -m src.main --run
```

`--profile` 只决定**新建**任务；不接受单独使用（必须带任务描述）。

## 四、评委的边界

- 只评 `.md/.txt/.rst`，跳过 `.agent_cache`、`.worktrees` 等目录；
- 材料总量封顶 `judge.max_chars`（默认 12000 字符）；
- 一次模型调用，`judge.max_output_tokens` 默认 3000
  （思考模式会消耗输出额度，800 不够，实测会被截断成空内容）；
- 分数低于 `judge.min_score`（默认 0.7）或 `verdict=fail` 都不放行；
- 解析失败、调用失败、没有文档 —— 一律不通过。

## 五、真实验证（真实 Key）

- 写作任务端到端：**5 次调用、10307 token、≈¥0.0063，status=done**，
  文字 lint 0 处，评委 score=1.00。
- 评委单独验证：1497 token，score=1.00。
- 验证总花费约 ¥0.03（含之前 tool_choice 的 400 与一次权限失败的写作任务）。

期间发现并修掉：评委 `max_output_tokens=800` 在思考模式下会把输出截断，
导致 JSON 解析失败；已提到 3000，并把原始输出保留到 `JudgeResult.raw_text`
方便下次排查。

## 六、测试

```
456 passed, 1 skipped
ruff F401,F841,E722  ->  All checks passed
```

新增 `tests/test_p2.py` 28 条：三个场景、工具收窄、Task.profile 继承、
文字 lint、Judge 解析/阈值/0-100 分制、验收分派、写入权限接线、
写作任务单轮编排等。

文件规模守卫：loop.py 759 行（<800），验收逻辑拆到
`src/harness/verification.py`（132 行）。

## 七、已知限制

- **PDF 未重新渲染**：本机缺 `html_to_pdf` 与渲染质检脚本；manifest 已刷新到
  115 段，但 PDF 里的代码片段仍是旧的。需在有工具链的机器跑
  `python docs/build_intro_pdf.py`。
- 文字场景的“拆子任务”能力保留，但 `run_pipeline` 对非 code 场景直接单轮执行，
  不走 Planner —— 避免 Planner 产出 pytest 验收命令。
- 文字 lint 是规则检查，主要覆盖中文重复句与常见套话；英文重复、语义级
  空洞仍要靠评委。
- 评委有主观性；阈值可调，关键交付物仍建议人工复核。
- `web` 默认开启；调研场景若关掉联网，只剩只读 + 评审。
