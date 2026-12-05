# 1.1.1 修复说明

这份副本从 `agent-forge 1.1.0` 复制而来，只修代码，不改产品方向。
原目录未动。

## 验证结果

```
426 passed, 1 skipped
python -m ruff check src tests docs bootstrap.py --select F401,F841,E722  ->  All checks passed
```

对比 1.1.0 在 Windows 上的基线：**18 failed / 406 passed / 1 skipped**。

## P0（阻断级）

1. **Windows 写文件全挂**
   `normalize_rel` 用 `os.path.normpath` 后没有转回 posix，Windows 返回
   `src\a.py`，而权限表与 `_path_allowed` 都按 `src/` 比较，导致 Coder /
   Tester / single 写任何文件都报“无权写入”（18 个失败中 16 个的根因）。
   修复：`normpath(...).replace("\\", "/")`，同时 `..` 检查也按归一后的形式。

2. **验收命令必然报错**
   `speed_up_pytest` 同时追加 `--lf` 和 `-p no:cacheprovider`。`--lf` 正是
   cacheprovider 插件提供的，禁用后 pytest 直接
   `error: unrecognized arguments: --lf`，所有任务验收失败。
   修复：去掉 `-p no:cacheprovider`，保留 `-x --lf --no-header -q`。

3. **Reviewer 超大 diff 假放行**
   先 `diff[:max_total]` 截断再分片，`chunks_total` 只统计截断后的部分，
   于是 coverage 仍可能是 full、照样 approved。实测 1000 字符 diff 只审
   250 字符仍放行。修复：记录 `truncated`，一旦截断强制 partial。
   同时把原来“在测试里重算切片”的假测试换成真正调用 `_run_review` 的回归。

4. **读缓存跨角色串味**
   磁盘缓存按 workspace 共享。Coder 读过 `src/a.py` 后，Tester 的新一轮
   `read_file` 只拿到“文件未变化（18 字符）”，而它从未见过内容。
   修复：`ToolContext.seen_reads` 只记录**本轮**已完整返回过的读缓存键；
   跨角色/跨运行命中时返回全文，同一轮重复读才压成短标记。

5. **`tool_choice="required"` 会让真实调用全部 400**
   1.1.0 为了压掉解释性文字把默认改成了 `required`，但 `deepseek-flash`
   处于思考模式，真实请求返回：
   `HTTP 400: Thinking mode does not support this tool_choice`。
   单测是 mock 的，抓不到。修复：默认改回 `auto`，并允许
   `model.tool_choice` 配置；需要强制调用时必须先用真实 Key 验证模型支持。

## 真实 API 验证

用真实 Key 共发 4 次请求（2 次 400 不计费；2 次成功合计 1759 token，约 ¥0.002）：

- `required` → HTTP 400，确认不支持；
- `max_retries=0` → 一次请求都没发（已修为至少 1 次）；
- 修正后 `auto` + `max_tokens=64` → 成功返回 `finish`，
  usage 为 291 prompt / 38 completion / 329 total，`cached_tokens=0`；
- 最小端到端任务（最多 2 步、验收打桩、联网关闭）→ **1 次调用完成**
  `status=done`，1430 token，约 ¥0.0018。

说明 function calling、`max_tokens`、usage/缓存字段解析、预算记账和
任务状态落定这条完整链路都是通的。

## P1

- `verify.argv` 在 Windows 上 `shlex.split(posix=False)` 会保留外层引号，
  `-k "not slow"` 变成带引号的参数。修复：去掉一层包裹引号。
- `verify.order` 用 `"lint" in command` 会把 `tests/test_lint.py` 误判为
  lint 命令。修复：改用 `\b(ruff|flake8|mypy|pylint)\b` 词边界匹配。
- `config.example.json` 与 `DEFAULT_CONFIG` 漂移（60K/0.6/6、50K、缺 review
  等）。已同步为 24K/0.7/4、100K，并补齐 review / max_output_tokens /
  max_total_backoff_seconds 等键。
- `context.max_context_chars=60000` 等旧值会通过 deep_merge 覆盖新默认。
  新增 `EXACT_MIGRATIONS`：只在值**恰好等于旧默认值**时迁移，用户手动改过
  的不动。
- `per_call_tokens` 死配置：接到 `_fit_call_budget`，发请求前按它再压一次。
- `model.max_total_backoff_seconds` 原来写在 `web` 下且没人读；已移到
  `model` 并真正传给 `llm.chat`。
- `guard.reset_task()` 没清 `prompt_tokens/completion_tokens`，导致
  `cost_yuan` 跨任务累计，“单任务费用上限”实际变成会话费用上限。已清零。
- `guard.cost_yuan` 对缓存命中按全价计，与 `costing` 的一折口径不一致。
  已统一为一折。
- `tool_run_tests` 超时文案硬编码 30s，改为读取配置。
- Reviewer 的每片审查调用接上节流、`max_tokens` 与 `cached_tokens` 记账。
- `llm.chat(max_retries=0)` 会一次请求都不发、直接报“无状态码”；已钳到至少 1 次。
- 两处 docstring 的 `\m` / `\e` 触发 SyntaxWarning，改为 raw string。
- `_is_external_ref` 会把工作区里真实的 `ext-*.txt` 误判为缓存引用；
  现在若同名文件确实在工作区内，按普通文件读取。
- 文档守卫：源码改动后已运行 `python docs/build_intro_pdf.py`，刷新
  `_snippets_manifest.json`；README 与素材清单的测试数同步为 418。

## 仍未处理（需要真机/真 Key 才能验证）

- `max_tokens=4096` 对 `write_file` 仍是硬上限：约 12K 字符以上的文件可能被
  截断成半个 JSON。建议后续按工具区分额度，或把默认提高到 8192。
- 未预期异常仍被记成 `llm_error`（语义不准，但已是 blocked + 可续跑）。
- 默认价格仍为 1 / 2 元每百万，与 README 引用的 2 / 0.2 元不一致；
  改它会改变 `max_cost_yuan` 的实际触发点，故未擅自改。
- **PDF 没有重新渲染**：本机缺少 `html_to_pdf` 与渲染质检脚本，
  `build_intro_pdf.py` 在刷新 manifest 后停在质检步骤。请在具备该工具链的
  机器上再跑一次，PDF 里的代码片段才会与源码同步。
