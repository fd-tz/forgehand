# 补丁对照表 · 2026-11-13 合集（v1.5 / v1.6 / v1.7）

对照对象：《AgentForge_11月13日补丁合集》——v1.5 改码施工单（CHG-01〜24）、
v1.6 完整施工单（CHG-25〜34）、v1.7 独立窗口与编辑器层操作说明。

本表只记录**代码事实**：每条卡在当前仓库里的落地位置与验收方式。
口径优先级：代码实测 › 本表 › README › 补丁原文。

---

## 一、总览

| 组 | 卡片 | 状态 |
|---|---|---|
| A 文档与配置（CHG-01〜10） | 10 | 已落地（交接文档不在本仓库，用 README「能力状态」承接） |
| B1 止血（CHG-11〜15） | 5 | 已落地 |
| B2 配套（CHG-16〜20） | 5 | 已落地 |
| C 红线（CHG-21〜23） | 3 | 遵守，未做改动 |
| D 待拍板（CHG-24） | 1 | 登记，不碰代码 |
| E 固定小洞（CHG-25〜28） | 4 | 已落地 |
| F 语义守卫（CHG-29〜30） | 2 | 已落地（零额外往返） |
| G 上下文（CHG-31） | 1 | 五步链已按序落地 |
| H 自动纠错（CHG-32〜33） | 2 | 已落地 |
| I 提速观测（CHG-34） | 1 | 已落地（只加观测） |
| v1.7 操作说明 | — | 可落地部分已接（LanguageProfile / 变更流字段 / 运行中只读） |

---

## 二、逐卡

### A 组 · 文档与配置

| 卡 | 要求 | 状态 | 落点 |
|---|---|---|---|
| CHG-01 | 把未实现项标成【目标架构 · 未实现】 | ✅ | `README.md`「能力状态：已实现 vs 目标架构」表 |
| CHG-02 | 口径链补成「实测日志 › 本文件 › 补丁」 | ✅ | 同上，表头写明口径优先级 |
| CHG-03 | 缓存命中口径改成实测值 | ✅ | README 数字口径段（不再写"不再烧穿"类承诺） |
| CHG-04 | 设计值不能叫实测 | ✅ | README 明示【EST】标注规则 |
| CHG-05 | 长任务预算口径 | ✅ | README 能力状态段 |
| CHG-06 | `config.example.json` 与 README 一致 | ✅ | 补齐 `ui.desktop_notifications`、`holes`、`rework.max_retries`；测试 `test_example_config_matches_defaults` 逐键比对 |
| CHG-07 | MIGRATIONS 补齐其余新配置迁移 | ✅ | `config.py::fill_missing_defaults()`，启动时补缺失键且不覆盖用户值；测试 `test_migrate_fills_missing_keys_without_overwriting` |
| CHG-08 | 清掉「开源发布 / 云端版本 / 一键分享」叙事 | ✅ | README 三处改写 + 「本地独立窗口 + APK 补充端」定案句 |
| CHG-09 | 不自相矛盾地铺多语言 | ✅ | README 能力状态标明「第二门语言 = 目标架构 · 未实现」 |
| CHG-10 | 待拍板条目数一致 | ✅ | 见本文 §三 |

### B1 组 · 止血

| 卡 | 要求 | 状态 | 落点 / 验收 |
|---|---|---|---|
| CHG-11 | compact 前后 history 配对校验 | ✅（此前已有，本轮复核） | `context.repair_history()` 在 `llm.chat` 前调用；结构性 400 走 `netcheck.is_structural_400` 不重试 |
| CHG-12 | 回炉链 retry_count + 硬熔断（3 次） | ✅ 本轮 | `Task.retry_count`、`failed_hard` 终态、`OrchestratorMixin._chain_retry_count/_trip_breaker`、`webui.rework_task` 共享计数与标题去重 |
| CHG-13 | 结构化病历单（file:line / expected / actual） | ✅ 本轮 | `src/harness/bug_report.py`：锚点提取 → 黑板 + `.harness/bug_reports/` → 追加末尾 user |
| CHG-14 | tool_call 埋点（kind/dup/delta） | ✅ 本轮 | `src/core/instrument.py` + `execute_tool` 回填 `ctx.last_meta` + `_log_tool_call` 写 JSONL |
| CHG-15 | 沙箱解析 `VAR=val` 前缀 | ✅（此前已有，本轮补反向断言） | `verify.split_env()`；`verify.check_program()` 反向断言 |

### B2 组 · 收尾配套

| 卡 | 要求 | 状态 | 落点 |
|---|---|---|---|
| CHG-16 | 专属止损建议 | ✅ 本轮 | `guard.SUGGESTIONS` 补 `verify_failed` / `failed_hard`，删掉误导性的「让 Planner 先拆子任务」 |
| CHG-17 | lessons 规则层 / 事件层分离 | ✅ 本轮 | `lessons.py`：`layer=rule/event`、`status=active/retired`、三元组去重、prompt 最多 3 条 / 400 字；新增 `test_quality`（AI005 / AI006） |
| CHG-18 | 任务结束清缓存、留哈希索引 | ✅ 本轮 | `ResultCache.index_add/index_get/cleanup_task`；`_cleanup_ext` 只删本任务 `ext-*.txt` |
| CHG-19 | 不放宽组数，认有效写入 | ✅ 本轮 | `rhythm.py`：12 组触发 + 最近 8 组窗口有 effective_write 才 allow_continue，否则 stalled；删掉 50 组硬上限 |
| CHG-20 | 续跑快照客观 / 引导分区 | ✅（已有，本轮补断言点） | `snapshot.py` 增加 `assert_points`，渲染「未完成断言」 |

### C 组 · 红线（未改动，逐条核对）

| 卡 | 要求 | 核对结果 |
|---|---|---|
| CHG-21 | 不放宽 group_limit 到 30/50；不删守卫 | ✅ 本轮把历史遗留的 `MAX_GROUPS_HARD=50` 删掉，改回 12 组 + 窗口判据 |
| CHG-22 | 不把病历单 / 快照塞进 system；不截断历史只留 system+快照 | ✅ 病 lint 与快照都追加末尾 user；`test_bug_report_is_appended_to_tail_user_message` 断言 system 不含具体报错 |
| CHG-23 | 不提前铺 Electron / Monaco / WebSocket / Node-TS / 多语言 | ✅ `langprofile.py` 只登记 python；无前端重写 |

### D 组 · 待拍板（不碰代码）

见 §三。

### E 组 · 固定小洞

| 卡 | 要求 | 状态 | 落点 |
|---|---|---|---|
| CHG-25 | HOLES 注册表（七字段 + 单独开关） | ✅ 本轮 | `src/core/holes.py`；`python -m src.main --holes` 逐条打印 |
| CHG-26 | ASSETS_WRITE 洞 | ✅（此前有 assets 权限，本轮纳入洞表） | `write_file`/`apply_patch` 走 `_require_hole`；二进制 `read_file` 仍拒绝 |
| CHG-27 | ENV_PREFIX 洞 + 反向断言 | ✅ 本轮 | `holes.ENV_PREFIX`；`check_program` 拒 `VAR=python rm -rf` |
| CHG-28 | 组合闭包 + python -c 形状 | ✅ 本轮（取"宽"方案：保留 python -c + 回显白名单） | `holes.ALLOWED_COMBOS`（C1/C2）、`verification._filter_inline_output` |

### F / G / H / I 组

| 卡 | 要求 | 状态 | 落点 |
|---|---|---|---|
| CHG-29 | intent 附带在已有 tool_call，零额外往返 | ✅ 本轮 | `tools.INTENT_SCHEMA`（write_file / apply_patch / run_tests）；`instrument.intent_text` |
| CHG-30 | 四个代码侧硬信号不可被 intent 覆盖 | ✅ 本轮 | 验收退出码 / 断言结果 / 状态机 / HOLES.enabled 均只看代码；`test_intent_cannot_override_failed_verify` |
| CHG-31 | 上下文五步链按序 | ✅ | ① `repair_history` ② tool_call 埋点 ③ 段序列快照 ④ 稳定/动态分层（模板里动态段在 `## 当前任务` 之后）⑤ 索引类能力显式标注未实现 |
| CHG-32 | 写文件返回前本地语法自检 | ✅（此前已有） | `tools._check_python_syntax`（ast.parse，毫秒级） |
| CHG-33 | 熔断在前、病历单在后 | ✅ 本轮 | `_try_rework` 先查 retry_count，再投喂病历单 |
| CHG-34 | per-call 时间戳 + A/B 四项 | ✅ 本轮 | `CallCost.ts/elapsed_ms/round_no`、`CostStats.ab_report()`、`--cost` 打印轮数 / token / 命中 / 耗时 |

### v1.7 · 独立窗口与编辑器层

| 项 | 状态 | 说明 |
|---|---|---|
| 变更流字段（file / delta / hash / intent） | ✅ | 复用 CHG-14 事件行，不另开 WebSocket |
| 运行中编辑区只读 | ✅（已有） | `webui.write_file` 在 `running` 时拒绝 |
| 人工保存纳入指纹失效源 | ✅ | 续跑按内容哈希逐条作废，人工改文件同样生效 |
| LanguageProfile 一条数据 | ✅ | `src/core/langprofile.py`（python 全域登记：扩展名 / 诊断 / 锚点 / 运行命令 / 无头 env / 洞） |
| 独立窗口壳（WebView2） | ✅ 本轮 | `core/desktop.py`：pywebview + WebView2 优先；`app`（Edge `--app`）/ `browser` 仅兜底，且降级会明说 |
| 调试（DAP / 断点） | ⛔ | 与 Job Object 超时 / 单写者 / 轮次预算冲突，按 v1.7 §6 明确不进 Ralph 循环 |
| 打包成 exe（交付准备） | ✅ 本轮 | `runtime.py` 分可写根 / 只读资源根；`packaging/` 提供 spec、入口、构建脚本与说明；验收命令改用本机 Python |

### v1.8 · 渲染模块与上下文记忆（11-14 补丁）

| 项 | 状态 | 落点 / 说明 |
|---|---|---|
| 三层记忆：全文 + 两级视图 | ✅ 本轮 | `src/core/memory.py`：`events/<task>.jsonl` 唯一事实来源；`views/rounds.jsonl` 一级、`views/project.md` 二级 |
| 摘要本地拼、零模型调用 | ✅ | `build_round_record()` 只读已有字段（段序列 / delta / thinking ≤200 / expected-actual / hole / hash） |
| 摘要不回写 messages | ✅ | 只在轮末落盘；`compact` 不再有机会改历史 |
| 全局总结不进 system / 版本化 / 硬上限 | ✅ | `project.md` 只追加变化段，`PROJECT_MAX_SECTIONS=40` |
| 按需回读计一次 READ | ✅ | `read_round` / `read_chunks` 注册为 `KIND_READ`，吃 dup 判定与 12 组计数 |
| 长文件四步（存全文 / 块索引 / 文件级摘要 / 按需回读） | ✅ | `memory.chunk_file` + `index.json chunks`；块按行切，短文件不切 |
| 主动读不绕 ext 两跳 | ✅ | `read_file` 直接给全文，支持 `start`/`end`；>12000 字符才切块 |
| 一份事件流四视图（后端） | ✅ | 事件写入 + `webui.events()` / `/api/events`（含 assets 清单）|
| 渲染四视图的前端（diff 高亮 / 素材预览） | ⏳ | 后端数据已就绪；前端未重写（等"只换壳 vs 原生 GUI"拍板） |
| 自动补全三层 | ⏳ | 已登记 `INLINE_COMPLETION` 洞（默认关）+ `LanguageProfile.completion`；Monaco/LSP 未接 |
| 切项目 = 重建上下文 + 审计 | ✅ | `webui.set_project` 重建任务库/控制通道/结果，写 `hole=PROJECT_ROOT_SELECT` 事件 |
| 项目根选择 UI（原生对话框 / 最近项目） | ⏳ | `browse()` 后端已有；顶栏下拉与拖拽未做 |
| 第三方内容红线 | ✅ | 未新增任意 URL 抓取；HOLES 仍只有固定端点 + 本机二进制插头 |

### v1.9 · GUI 优先与工作台三视图（02:24 需求）

| 项 | 状态 | 落点 / 说明 |
|---|---|---|
| 去掉终端，直接进页面 | ✅ | 无参数 / 双击 → `cmd_ui()` 直开工作台；`--menu` 保留终端菜单 |
| 双击不弹黑框 | ✅ | `runtime.hide_console_if_owned()`：只隐藏本进程新建的控制台（从 cmd 启动不动） |
| 无控制台时日志不丢 | ✅ | stdout 改写到 `.harness/app.log`；崩溃堆栈可查 |
| 编辑器 / 变更流 / 素材 三视图 | ✅ | `webui_page.py` 页签 + 表格 + 素材缩略图；数据来自 `/api/events` |
| 底部状态栏 | ✅ | 项目 / 任务 / 状态 / 记忆计数 / token·命中·花费 |
| 最近轮次视图 | ✅ | `/api/events` 返回 `rounds[-8:]`，右下角「最近轮次」 |
| 素材预览接口 | ✅ | `/api/raw` 只放行图片后缀（≤2MB），其它一律拒绝 |
| 单文件版 exe（中文路径 / D 盘） | ✅ | 默认产物 `dist\Forgehand.exe`：解包到 `%TEMP%` ASCII 目录，实测中文目录与 D 盘 GUI 均 HTTP 200 |
| 启动诊断 `--diagnose` | ✅ | 写 `diagnose.txt`（路径/Python/窗口后端/端口/桥接）；GUI 启动失败自动写并弹框 |
| 品牌图标 | ✅ | exe 图标 = 定稿包 06（7 档 ico）；页面 favicon/标题栏 = 09（`/api/icon`）；页面标题改「锻匠 · Forgehand」 |
| 项目目录内启动报 PYI 错误 | ✅ 已解决 | 根因：项目文件夹带低完整性沙箱 ACL，exe 继承后无法解压到 `%TEMP%`。`dist\启动.cmd` 自动复制到桌面再启动；同 exe 在桌面 / D 盘 / `C:\Temp` 实测均正常 |

### v1.9 · 止损修订（读循环勘误）

| 项 | 状态 | 落点 / 说明 |
|---|---|---|
| stalled 升为主刹车 | ✅ | `rhythm.STALL_DRY_GROUPS=8`：连续 8 组无有效写入即 stalled；loop_detected 退回 36 次保险丝 |
| 有效写入按净 delta | ✅ | 同一文件本轮 `+N-M` 相抵后仍非零才算；内容未变（delta=0）不算 |
| 探针文件不算写入 | ✅ | `_selfcheck_* / _tmp_* / probe_* / scratch_*` 一律排除（对应截图里"写自检脚本再删"） |
| 软止损 + 一步自证 | ✅ | 首次 stalled 不 finish：注入病历单 + 要求 `intent.target_file/change/evidence`，放行一小（≤12 次）；不合格 → `self_proof_failed` 硬止损 |
| 自证进快照客观区 | ✅ | `snapshot.build(proof=...)`，客观区渲染 target_file / change / evidence 或失败原因 |
| 所有止损都写快照 | ✅ | BudgetExceeded / LLMError / 未预期异常 / 软止损均调用 `_capture_snapshot` |
| 埋点补 file 字段 | ✅ | READ / VERIFY / CLEAN / 失败读都会带 `file`（从 path/target/url 推导） |
| delta 口径统一为字节 | ✅ | 写入按 UTF-8 字节数，删除按文件大小；界面与快照同源 |
| 新 reason 配套建议 | ✅ | `guard.SUGGESTIONS["self_proof_failed"]`；lessons 映射同步 |

### v1.10 · 首次引导与编辑器（本轮需求）

| 项 | 状态 | 落点 / 说明 |
|---|---|---|
| 程序内首次使用说明 | ✅ | `#welcome` 模态：选项目 / 填 Key / 建任务 / 面板操作 / exe 位置提醒；localStorage 记住"不再显示"（**已由 v1.22/v1.23 取代：服务端 `ui.welcome_seen` + 关窗上报**），顶栏「使用说明」随时重开 |
| 面板可拖拽 / 收起 / 全屏 | ✅ | 侧栏与日志之间的拖拽条；「侧栏」「日志」收起；「全屏」编辑器占满（Esc 退出）；布局存 localStorage |
| 代码渲染（高亮 + 行号 + 诊断标记） | ✅ | 透明 textarea + 高亮层 + 行号栏；Python/JS/JSON/MD/HTML 词法高亮；诊断行在行号栏标 `›` |
| 幽灵补全 | ✅ → 已改本地 | 默认**本地补全**：按语法给候选 —— 参数/局部变量、文档标识符、导入模块、库成员（`os.`/`Path.`）、内置函数；字符串/注释不补、类型不明不猜；↑↓/Tab/Enter/Esc、Ctrl+Space；不调模型、不花 Key。模型接口保留但默认关闭（`holes.INLINE_COMPLETION=false`） |
| 自纠错（解释 / 修复建议） | ✅ | 「解释」「修复建议」按钮人工触发 `/api/assist`（max 900 token）；修复结果带代码块可一键应用；不挂在保存钩子上 |
| 编辑器接口拆分 | ✅ | `harness/editor_api.py`；`webui.py` 回到 800 行内 |
| VS Code 式编辑器 | ✅ | 本地打包 CodeMirror 5（`/static/`，不走 CDN）：行号、折叠、活动行、括号匹配/自动闭合、`Ctrl+F` 查找、`Ctrl+/` 注释、撤销历史 |
| 同名变量高亮 | ✅ | 光标所在词（或选中词）在全文 `markText` 高亮，最多 400 处；`cm-occ` 样式 |
| 光标/编辑修复 | ✅ | 弃用"透明 textarea + 高亮层"（其滚动同步会导致光标跳、部分行不可编辑），改用 CodeMirror 原生编辑层 |
| 渲染增强 | ✅ | 语法 token 配色、活动行、选择高亮、折叠标记、诊断行底色 + 行号标记、光标行列状态 |
| 双击仍弹终端 | ✅ 已修 | 改成 **windowed 子系统**（双击完全没有控制台）；从 cmd 启动时 `runtime.attach_console()` 用父进程 stdout 句柄接回输出（重定向到文件也不丢） |
| 智能诊断覆盖原文件 | ✅ 已修 | fix 改为结构化 `edits`（old/new），前端**只替换命中的片段**；匹配不唯一或找不到就跳过并提示，不再整文件覆盖 |
| 快捷键 | ✅ | `Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z` 撤销重做、`Ctrl+F` 查找、`Ctrl+H` 替换、`Ctrl+G` 跳行、`Ctrl+/` 注释、`Ctrl+D` 复制行、`Ctrl+Space` 补全、`Ctrl+S` 保存 |
| 补全看不见 | ✅ 已修 | 补全结果改为**光标旁的灰色浮签**（`ghostChip`）；请求带序号防串台；失败直接显示原因（缺 Key / 已关闭 / 网络） |
| 解释挡代码 | ✅ 已修 | AI 输出移到**右侧可拖拽面板**（AI 输出 / 运行结果两个 tab），不再用浮层覆盖编辑器 |
| 程序内运行 | ✅ | 「运行」跑当前 `.py`（30s 超时），「跑测试」在项目根跑 `pytest -q`（180s）；输出/退出码/耗时显示在右侧面板；`/api/run` 只允许项目内文件 |
| exe 中文路径 WebView2 | ✅ 有兜底 | `runtime.prepare_clr_bridge()` 复制 pythonnet 运行库到英文目录再加载；失败才降级 app 窗口（日志写明原因） |

---

## 三、待拍板（不碰代码，登记）

原 7 件 + v1.6 新增 2 件 + 两处旧确认：

1. `$3` 买断 vs `¥5` 月卡（与 §3 定价数学同题，合并一次拍）。
2. 企业版计价（建议 ¥600/年起含 5 席位）。
3. 英文缩写 FH → FJ（中文「锻匠」保留；改名要算钥匙串服务名迁移成本）。
4. 开源 MIT → 闭源（拍完再一起替换 README / 封面 / P4 三处）。
5. 「复制到桌面」是否最终交付形态；长任务「整体试用」自动还是手动。
6. UE5 适配范围（只做 C++/配置/Python 文本层，还是让 AI 碰蓝图资产）。
7. 3D/UE 技术栈：指定还是让 AI 自选。
8. intent 走「每次 tool_call 附带」还是「拒绝后补一次」——**当前按前者落地**（零额外往返）。
9. `python -c` 收不收参数形状 ——**当前取宽方案**（保留 + 回显白名单）。

两处旧确认：

- RW-002 那 44 轮是自动回炉还是 UI 逐轮点的？——本仓库现在是 **UI 回炉**（`webui.rework_task`）
  加 **自动回炉**（`rework.enabled`，默认关）两条路，两条都受 3 次熔断约束。
- 回炉计数按父任务还是子任务累计？——**按链（父任务）累计，子任务共享**，落在 `Task.retry_count`。

---

## 四、本轮改动清单

新增：

- `src/core/holes.py`、`src/core/instrument.py`、`src/core/langprofile.py`
- `src/core/memory.py`（v1.8 三层记忆：事件 / 两级视图 / 分块 / 回读）
- `src/core/runtime.py`（打包形态：可写根 / 资源根 / 本机 Python 解析）
- `src/core/desktop.py`（WebView2 独立窗口，三档降级）
- `src/core/selfcheck.py`（`--diagnose` 环境自检）
- `src/core/memory.py`（v1.8 三层记忆：事件 / 两级视图 / 分块 / 回读）
- `src/harness/editor_api.py`（补全 / 解释 / 修复建议接口）
- `src/harness/media.py`（素材预览与图标读取）
- `src/ui/commands.py`（只读 CLI：洞清单 / 诊断）
- `src/harness/bug_report.py`
- `src/prompts/scenes/*.md`（随包场景模板，首次运行播种到 `.harness/prompts`）
- `src/ui/assets/*`（定稿包图标：glyph / badge）
- `packaging/`（`forgehand.spec`、`forgehand_entry.py`、`build_exe.ps1`、`README.md`）
- `tests/test_holes.py`、`test_instrument.py`、`test_bug_report.py`、
  `test_patch_foundations.py`、`test_patch_guards.py`、`test_desktop.py`、
  `test_memory.py`、`test_ui_shell.py`、`test_editor.py`

修改：

- `src/core/`：`tools.py`（洞 + delta + intent）、`cache.py`（索引 / 清理）、
  `config.py`（默认补齐）、`guard.py`（建议文案）、`rhythm.py`（8 组窗口）、
  `costing.py`（A/B 四项）、`context.py`（规则层注入口径）、`ailint.py`（test_quality）
- `src/harness/`：`loop.py`、`round_support.py`、`orchestrator.py`、`tasks.py`、
  `lessons.py`、`snapshot.py`、`verify.py`、`verification.py`、`webui.py`
- `src/main.py`（`--holes`、配置补齐提示、`--cost` 四项）
- `README.md`、`config.example.json`

---

## 五、验收

```powershell
python -m pytest tests -q
python -m ruff check src tests --select F401,F841,E722
python -m src.main --holes
python -m src.main --status
python -m src.main --cost

# 打包形态（见 packaging/README.md）
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
dist\Forgehand\Forgehand.exe --version
dist\Forgehand\Forgehand.exe --ui --window webview
```

结果以本地实际输出为准；本文档不预填"通过"。
本机已验证：exe 可构建、`--version/--holes` 正常、首次运行在 exe 旁生成
config 与 `.harness`、`--ui --window webview` 能开窗口并返回 200。

### v1.11 · 安装向导与续跑/解释修复（本轮）

| 项 | 状态 | 落点 / 说明 |
|---|---|---|
| 单文件安装向导 | ✅ | `packaging/installer.py` + `build_installer.ps1`；产物 `dist\Forgehand-Setup.exe`（内含主程序），欢迎→目录/选项→进度→完成；免管理员，桌面/开始菜单快捷方式，HKCU 卸载项 |
| 续跑死循环 | ✅ 已修 | 续跑前 `guard.reset_task()` 新开任务预算；并在续跑前先复验，已通过就直接标 done（不再重跑模型） |
| 已完成后仍显示硬止损 | ✅ 已修 | 复验通过的任务直接收尾，`last_abort` 清空；任务卡显示 done |
| 长文件解释无输出 | ✅ 已修 | 解释改用非推理模型（`deepseek-chat`，失败回退主模型）；代码上限 12K；空返回给出明确提示；有选区时只解释选区 |
| 安装/卸载自测 | ✅ | 静默安装→启动→卸载全链路实测；卸载前按进程名结束 onefile 子进程，目录能删干净 |

### v2.0 · 外部插件与生态形态（本轮结论：主包不实现，另立可选包）

| 项 | 状态 | 说明 / 我的判断 |
|---|---|---|
| 插件形态 | ⏸ 未进主包（按定案） | 单独、不附带、主包零 import；接入靠本地 manifest 登记，启动不扫全盘、不拉清单 |
| 官方源 | ⏸ 不做平台 | 随包离线清单 + 用户按需勾选；不做账号、上传、审核、在线撤销 |
| 接口契约 | 设计保留 | `api_version` / `requires_core` / publisher·id 命名空间；不匹配禁用并提示 |
| 事实层 `audit()` | 设计保留 | append-only，插件无权写/删/绕过；它改过什么必须留痕 |
| 关止损 → 换策略 | 设计保留 | 不做 `disable_guard` 总闸；行为仪表可注册终止判据，资源硬顶仍需用户显式填数 |
| 行为差异快照 | 设计保留 | 存档记 plugins + deviations + acknowledged_at，仍是同一事件流的投影 |

**我的判断（不跟着补丁照抄）**：
1. 现在最该补的不是插件，而是**主包能不能自己把一件事做完**。插件是放大器，核心不稳时接插件只会放大失败。
2. 官方源只该出 3–5 个纯文本资源（素材预设、导出模板、字标/回放封面、手艺簿规则、第二语言 Profile），
   不做 SDK / 脚手架 / 开发者计划——那些会把"本地优先"重新拖回平台。
3. 如果将来做，先做**只读资源库**（目录 + index.json，不执行代码），能力插件最后做；
   插件登记与行为差异快照先落，再谈执行。

### v1.12 · 验收命令自动生成（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 测试发现 | ✅ | `harness/discovery.py`：pytest 配置 testpaths → 常见 tests 目录 → 任意测试文件 → npm test；只读、离线 |
| Planner 子任务自动补验收 | ✅ | `_autofill_acceptance()` 在 `_run_children` 前执行；命令为空或路径不存在时用发现结果替换，保留 assert_points |
| 验收兜底同源 | ✅ | `_verify_fallback` 用同一份发现结果，不再硬编码 `tests/` |
| UI 新建任务默认命令 | ✅ | 从 `python -m pytest tests/ -q` 改为 `python -m pytest -q` |

### v1.13 · 验收失败分类（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 失败分类 | ✅ | `harness/failure.py`：syntax / missing_dependency / import / collection / assertion / timeout / permission / command / unknown，带 file:line |
| 无 traceback 也有病历 | ✅ | 命令写错、模块缺失、超时也会给自动修复轮一份「类型 + 定位 + 下一步 + 原始输出」 |
| 分类只陈述事实 | ✅ | 不写"这样更安全/更危险"之类判断；断言失败仍按 expected/actual 改实现 |

### v1.14 · 自主完成率指标（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 口径固定 | ✅ | `自主完成率 = 未人工续跑就 done 的任务 / 全部 done`；自动修复轮不算人工介入 |
| 计算模块 | ✅ | `harness/metrics.py`：总数/done/clean/blocked/failed_hard/续跑次数/修复次数 |
| 状态栏展示 | ✅ | 底部 `自主 x/y（z%）`；`/api/state` 同时返回 `autonomy`，便于以后做趋势 |

### v1.15 · TDD 两红与只读资源库（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| TDD 两红区分 | ✅ 可选（`rework.tdd`，默认关） | Tester 只断言红 = 预期红，任务通过；语法/导入/测试路径错误仍判失败 |
| Tester 先行 | ✅ 同开关 | Tester 子任务排到 Coder 前，并给 Coder 补上依赖；不开 TDD 时行为不变 |
| 只读资源库 | ✅ | 目录 + `index.json`；显式「接入目录」才读一次；`resources.json` 登记；拒绝 `.py/.exe/.bat` 等；只登记不复制、不执行 |
| UI/浏览器级验收 | ⏸ 暂缓（有理由） | 需要 Playwright/浏览器驱动，违背主包零依赖；作为能力插件更合适，等只读资源库稳定后再做 |

### v1.16 · 第一分钟与半件作品（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 官方源样例作品 | ✅ | 随包内置 1 个 `sample_snake`：离线 HTML 小游戏 + `sample.json` 回放；不填 Key 也能打开、看回放、点「照着改一句」 |
| 首次体验不碰 Key | ✅ | 左下「样例作品」卡片：打开 / 看回放 / 照着改一句；打开走独立窗口，静态文件只读 |
| 半件作品页 | ✅ | 任务 blocked 时详情卡多一块：最后跑过的版本还在 + 「换个说法 / 从上一版继续 / 看回放」三个按钮 |
| 回放 | ✅ | 样例回放读 `sample.json`；真实任务回放仍走同一份事件流（变更流），不新开机制 |
| 能力插件执行层 | ⏸ 暂缓 | 只读资源库 + 样例已落；执行插件仍等 manifest/事实层稳定，不引外部依赖 |

### v1.17 · 路径选择按钮（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 原生文件夹选择 | ✅ | `/api/pick-folder` 走 PowerShell FolderBrowserDialog；项目路径「选择文件夹…」、子目录「选择…」、资源库「接入目录」都不再要求手填绝对路径 |
| 原生文件选择 | ✅ | `/api/pick-file`；编辑器「打开文件…」选完自动打开，只接受项目内文件（越界 400） |
| 兜底 | ✅ | 取消返回空、弹框失败提示「可手动填路径」；不阻塞页面 |

### v1.18 · 界面细节审计（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 布局不再写死高度 | ✅ | 去掉重复的 `.main{height:calc(100vh-57px-30px)}`，改成 `body` flex 列 + `main flex:1` + 底部状态栏常驻，窗口缩放不再顶掉/裁切 |
| 顶栏不溢出 | ✅ | 项目路径改弹性宽度；暂停/继续/停止留在顶栏，其余收进「更多」菜单，1280 宽不再横向溢出 |
| 按钮无冲突 | ✅ | 静态守卫：ID 唯一、所有 `onclick` 都有对应函数、`pickDir` 变量与函数改名为 `pickSubdir` |
| 子目录选择修正 | ✅ | 原生选择框返回绝对路径，前端换算成项目内相对路径再进入（之前会把绝对路径塞给相对接口） |
| 选择框 | ✅ | 项目 / 子目录 / 资源库 / 打开文件统一走原生对话框 |

### v1.19 · 任务成果与「人话」停止原因（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 看作品 | ✅ | 任务详情「看作品」：有 `index.html` 就在独立窗口预览；没有则提示可打开文件夹 |
| 打开文件夹 / 看代码 | ✅ | 不用翻项目树；代码在右侧面板只读展示，不强迫非程序员看 |
| 停止原因说人话 | ✅ | `verify_failed → 自动验收没通过`、`budget_exceeded → 额度用完了` 等；原始 reason / 下一步 / 审查结论收进「技术细节」折叠 |
| 半件作品按钮 | ✅ | 看作品 / 打开文件夹 / 看代码 / 从上一版继续 / 换个说法 / 看回放 |
| 接口 | ✅ | `/api/artifacts`、`/preview/<task>/<file>`（只放静态文件）、`/api/artifact`（preview/reveal/code） |

### v1.20 · 一键启动与任务成果（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 一键启动跑作品 | ✅ | 导出脚本优先识别包入口（`*/__main__.py` → `python -m 包`），其次 `src/main.py` / `main.py` / `app.py` / `run.py`；README 只在找不到入口时兜底 |
| 运行作品按钮 | ✅ | 任务详情新增「运行作品」：直接在工作区启动包入口或 main.py，不要求用户懂命令行 |
| 成果接口 | ✅ | `/api/artifacts` 返回作品/图片/代码/可运行入口；`/api/artifact` 支持 preview / run / reveal / code |
| 人话错误 | ✅ | 运行失败会提示「可以点打开文件夹手动运行」，不再只丢一句技术报错 |

### v1.21 · 补全插件（C++ / HTML / Python）与页面整理（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| 补全插件类型 | ✅ | `index.json` 增加 `type:"snippets"` + `language` + `trigger/insert`；只读、不执行代码 |
| 三种语言 | ✅ | C++（`clike` 模式，`.cpp/.h/.hpp`）、HTML、Python；输入 trigger 即补全 |
| 插件来源 | ✅ | 桌面三份样例：`锻匠插件_Cpp标准库`、`锻匠插件_HTML标签`、`锻匠插件_Python库`；「资源库 → 接入目录」逐个接 |
| 页面整理 | ✅ | 资源库 / 运行上限 / API Key / 外观 改成可折叠卡片；侧栏默认更短，样例作品仍在首屏 |
| 接口 | ✅ | `GET /api/snippets?lang=`；接入后编辑器按当前语言合并触发器，去重 |

### v1.22 · Python 库补全插件 / 插件说明书 / 欢迎页只弹一次（本轮）

| 项 | 状态 | 说明 |
|---|---|---|
| Python 标准库补全 | ✅ 内置插件 | `src/ui/plugins/python_stdlib/modules.json`（69 个模块、`dir()` 生成）；输入 `turtle.` 后 `pe` → penup / pencolor / pendown；`/api/pylib?module=` 只读查询 |
| 插件说明书 | ✅ | `src/ui/plugins/PLUGIN_GUIDE.md` + 桌面 `锻匠插件开发说明.md`；工作台「资源库 → 插件说明」可直接看；写明 snippets/assets 两类 manifest、校验、安全边界 |
| 欢迎页只弹一次 | ✅ | 改用服务端 `ui.welcome_seen` + `/api/welcome`，不再依赖 localStorage（端口变化导致重复弹窗的根因） |

### v1.23 · 欢迎页关闭边界（R27）

| 项 | 状态 | 说明 |
|---|---|---|
| 关窗口也算看过 | ✅ | 欢迎页仍打开时，窗口 `pagehide` / `beforeunload` 用 `navigator.sendBeacon('/api/welcome')` 上报；下次启动不再弹 |
| 不依赖 localStorage | ✅ | 仍以服务端 `ui.welcome_seen` 为唯一事实源，端口变化不影响 |

### v1.24 · R28 完整生成链 P0（主体接线）

| 项 | 状态 | 说明 |
|---|---|---|
| stalled 变「步」口径 | ✅ | 连续 8 步无有效写入即判 stalled（`STALL_DRY_STEPS=8`）；loop_detected 只在有有效写入的满组重复时触发，不再误吞 8 步空转 |
| 软止损注入时序 | ✅ | `_record_activity` 只挂起，等 tool 消息 append 后 `_flush_soft_stop()` 再注入，历史顺序恒为 assistant(tool_calls)→tool→user（软止损） |
| 人补意图度量 | ✅ | `Task.hint_count` + `add_hint` 计数 + `metrics.summary()["hints"]` + 状态栏「补意图 N 次」 |
| 第 N 轮读第 N-1 版 | ✅ 回归测试 | 新轮重置 step_cache；`test_second_round_reads_previous_round_write` 守住 |
| R27 P2 清理 | ✅ | 欢迎页关闭上报加 fetch keepalive 兜底 + 一次性标记；`test_docs` 正文数字守卫改指真实 HTML；v1.10 历史行加注 |
| 暂缓（R29） | ⏸ | 墙钟熔断、audit 六字段、有效写入产出集判据、版本/回滚、回放视图、PLG-01/02/03 |

### v1.25 · R29 墙钟 / 面板四项 / audit 六字段 / 软止损边界

| 项 | 状态 | 说明 |
|---|---|---|
| 墙钟熔断 | ✅ | `budget.max_wall_minutes`（默认 30，0=不限）；`BudgetGuard.check_wall_clock()` 在 `next_round` **和轮内每次 LLM 调用前后**检查，超时抛 `wall_clock_exceeded` 带建议；`reset_task` 重置起点 |
| 面板四项 | ✅ | 花费卡改为「请求 / 实付 / 命中 / 已等」四项，token 降二级 |
| audit 六字段 | ✅ | `_audit` 每条 JSONL 补 `kind/file/content_hash/hole/delta/dup`，与快照/日志同源 |
| 软止损批处理 | ✅ | 多 `tool_calls` 时把 `_flush_soft_stop()` 移到整批之后，不再丢剩余调用（R28 D4） |
| 自证放行窗口 | ✅ | 自证通过后 `rhythm.dry_steps=0`，第 9 步不会立刻再 stalled（R28 D5） |

### v1.26 · 当前版 / 版本历史 / 一键回滚（R30）

| 项 | 状态 | 说明 |
|---|---|---|
| 版本记录 | ✅ | 每次**有效写入**后，`harness/versions.py` 把落盘文件存进 `.harness/versions/<任务>/0001/`，meta.json 带版本/时间/文件表；默认保留最近 30 版 |
| 版本历史 | ✅ | 任务详情「版本历史」→ 右侧面板列出 vN / 时间 / 文件，点「回滚」恢复该版 |
| 一键回滚 | ✅ | `POST /api/rollback` → 仅覆盖任务工作区文件，不碰 `.harness` 用户数据之外的内容 |
| 当前版 | ✅ | 工作区即当前版；版本链用于回退，不做分支 |

### v1.27 · R31 主程序收口（CHG-27B）

| 项 | 状态 | 说明 |
|---|---|---|
| 工作集裁剪 | ✅ | `docs/CHG-27B_主程序收口清单.md`：变现 / 移动遥控 / 入口注册 / 发布 / 企业版全部后置，只保留主程序 + 底盘；触发条件写清 |
| 有效写入第三判据 | ✅ | 除净 delta / 产出集外，新增「指纹变了」：同内容重写即使 delta 非零也不算有效写入（`_round_hashes`） |
| audit dup | ✅ | step_cache 快捷路径也写 audit 行（`dup=true`），不再只有 logger/事件里有 dup |
| 写作作品预览 | ✅ | 写作任务点「看作品」→ 无 HTML 时右侧渲染 `article.md/.txt` 正文（README 排除）；toast 相同内容去重、最多 4 条 |
| 文档同步 | ✅ | 版本元数据 `meta.json` 的旧措辞同步；v1.26 行更新 |

### v1.28 · R32 回放视图与 tag

| 项 | 状态 | 说明 |
|---|---|---|
| 回放时间线 | ✅ | 任务详情「看回放」→ `GET /api/replay?task_id`：轮次 + 事件步骤（tag / stage / file / Δ / hash / dup），来自同一份 append-only 事件流 |
| tag | ✅ | 事件投影带 `[core-step]`；`[plugin]` 预留给链外插件（当前无写入者） |
| 不新开机制 | ✅ | 只读 `.harness` 事件与轮次记忆，无新存储、不改六项接线；无事件时回退变更流 |
| 写作导出修复 | ✅ | 写作/研究导出改用**任务工作区**（`.worktrees/<任务>`）找 `.md/.txt`，README 排除；不再从 UI 项目根空找导致「导出失败/桌面没有」 |

### v1.29 · R32 长文件诊断抽取 + 写作导出修复

| 项 | 状态 | 说明 |
|---|---|---|
| 长文件抽取 | ✅ | `harness/code_context.py`：AI 解释/修复前按光标行 ±80 行 + 所在 def/class 块 + 文件头 imports 抽取，限制 12K 字符；不再把长文件整篇截断 |
| 光标定位 | ✅ | 前端 `/api/assist` 带 `line`（编辑器光标行）；`UIServer.assist` 五参数直通；返回 `range=[start,end]`，长文件诊断能定位到具体片段 |
| 写作导出 | ✅ | 写作/研究导出改用**任务工作区**（`.worktrees/<任务>`）找 `.md/.txt`，README 排除；任务工作区为空才回退 UI 项目根 |

### v1.30 · R33 插件三件套（PLG-01 / 02 / 03）+ R32 P2 清账

| 项 | 状态 | 说明 |
|---|---|---|
| PLG-01 投影 | ✅ | `harness/projection.py`：同一份成品 → 网页 / A4 打印 / 数字屏三视图；任务详情「投影」→ `/api/plugin`，`@media print` A4；只读成品 |
| PLG-02 词表事件 | ✅ | 资源库接入写 `[plugin]` 事件（`.harness/events/plugin.jsonl`）；回放合并显示 |
| PLG-03 端点 Profile | ✅ | `endpoint_profiles` + `active_profile`；`/api/plugin` 保存/启用命名 Profile（只换 base_url/model，核心零分支）；默认不预置 |
| R32 P2 | ✅ | 回放轮次键名规范化、assist 面板展示抽取行范围、写作导出「任务工作区优先」、handoff 数字修正 |

### v1.31 · R34 四轮同文件回归 + R33 P2

| 项 | 状态 | 说明 |
|---|---|---|
| 四轮同文件回归 | ✅ | `tests/test_r34.py`：同一 `src/index.html` 连写 4 轮，第 N 轮读到 N-1 版（v1/v2/v3 均在工具输出中），`hint_count=0`，audit 六字段齐全 |
| 回放 plugin 归属 | ✅ | `plugin_events` 带 `task_id`；`/api/replay` 只合并全局 + 本任务事件，按 ts 排序 |
| HTML 投影渲染 | ✅ | 成品为 `.html` 时 screen/print 直接渲染（不再转义成源码文本）；数字屏去标签取摘要 |
| 文档 | ✅ | `replay.py` docstring 更新（`[plugin]` 已有 PLG-01/02 写入者） |

### v1.32 · R35 P2 清账（回放边界 / 投影资源 / 测试）

| 项 | 状态 | 说明 |
|---|---|---|
| 回放 plugin 边界 | ✅ | `plugin_events.recent(root, 0)` 先读全量、按任务过滤后再截最近 30 条；其它任务事件再多也不挤掉本任务 |
| HTML 投影资源 | ✅ | 投影注入 `<base href="/preview/<task>/">`，相对 img/css/js 指向任务预览；数字屏先移除 `<style>/<script>` 再取纯文本 |
| README | ✅ | 新增「链尾投影 / 插件」章节（投影三视图、`[plugin]` 回放、端点 Profile） |
| 测试 | ✅ | 回放 40 条干扰事件过滤、HTML base/style 去除、四轮回归设 `_current_task` + 每轮新 ToolContext + 版本链 4 版 |

### v1.33 · R36 启动画面 + 工作区回退

| 项 | 状态 | 说明 |
|---|---|---|
| 启动画面 | ✅ | `packaging/splash.png`（锻匠 / 正在启动请稍候）随 onefile 打包；窗口就绪后 `runtime.close_splash()` 关闭，避免双击后被误认为卡死 |
| 工作区回退 | ✅ | UI 直接打开项目、任务写在项目根（无 `.worktrees`）时，`artifacts.workspace_for(..., project)` 回退项目根；「打开文件夹/看作品/导出」不再 WinError 2 |

### v1.34 · R37 CHG-27C 文件层不变量

| 项 | 状态 | 说明 |
|---|---|---|
| 版本锚点 | ✅ | `read_file` 返回首行 `【版本 <sha256 前12位>】`；write/apply 可用 `expected_version` |
| 冲突拒绝 | ✅ | `expected_version` 不匹配抛「版本冲突」，回传最新内容供自改重试，零覆盖 |
| 原子写 | ✅ | `write_file` / `apply_patch` 走临时文件 + `os.replace`，不再出现半截文件 |
| 口径自检 | ✅ | `docs/CHG-27C_口径自检.md`：四行自检、文件层不变量、验收 v3 增量、不搬清单 |

### v1.35 · R38 R37 P2 清账

| 项 | 状态 | 说明 |
|---|---|---|
| 缓存路径版本锚点 | ✅ | 重复读/跨角色缓存命中/外置取回均前置 `【版本 …】` |
| 范围读不串缓存 | ✅ | 带 `start/end` 的 read 绕过结果缓存；先切片后整读仍返回全文 |
| 原子写清理 | ✅ | 临时名带 pid，`finally` 删除，`os.replace` 失败不残留 `.tmp-atomic` |
| 写后回传版本 | ✅ | `write_file` / `apply_patch` 响应追加 `【版本 <新>】`，链式 expected_version 不必重读 |

### v1.36 · R42 模型自选 + 界面语言

| 项 | 状态 | 说明 |
|---|---|---|
| 对话模型自选 | ✅ | 设置区「对话模型」：DeepSeek（默认）/ OpenAI / 智谱 / 通义 / Kimi / 自定义；任意 OpenAI 兼容地址 + 模型名，Key 仍走「API Key」 |
| 7 种内置语言 | ✅ | 简中（默认）/ English / 日本語 / 한국어 / Español / Français / Deutsch；`/api/i18n` 下发，header 下拉即切 |
| 插件语言包 | ✅ | `.harness/locales/<code>.json` 或 `src/ui/plugins/<插件>/locales/<code>.json`；`{"code","name","messages"}`，不改代码即可加语言 |
| 大文件编辑 | ✅ | 编辑器读写上限 512KB/2MB → 16MB/16MB；>1.5MB 自动「大文件模式」关高亮/补全，仍可编辑保存 |

### v1.37 · R44/R45 分段读 + 托盘

| 项 | 状态 | 说明 |
|---|---|---|
| 1.5M 总闸拆三条 | ✅ | 读取按行窗口（2000 行/段、全局行号、全文 version、续读指针）；高亮/同名查找只算 viewport；补全只取光标 ±400 行 |
| 大文件分段加载 | ✅ | `/api/fileinfo` + `/api/filewindow`；UI 逐段读取并显示百分比，不再一次性整文件 JSON |
| 关闭到托盘 | ✅ | 点 X 隐藏窗口到托盘；托盘双击/菜单「显示锻匠」恢复，「退出」才真正结束进程 |

### v1.38 · R46 托盘 + 按压反馈

| 项 | 状态 | 说明 |
|---|---|---|
| 关闭到托盘 | ✅ | 点 X 隐藏到系统托盘；托盘双击/菜单「显示锻匠」恢复；「退出」结束进程（Windows ctypes，无新依赖） |
| 按压反馈 | ✅ | 按钮/页签/菜单/弹窗列表/作品卡片按下时下沉 + 变暗 + 内阴影，与 hover 区分 |

### v1.39 · R47 语言跟随系统

| 项 | 状态 | 说明 |
|---|---|---|
| 默认跟随系统 | ✅ | 首次启动不写语言时按 Windows 系统 UI 语言选择；识别不到回退简体中文 |
| 设置可改 | ✅ | 语言下拉新增「跟随系统」；也可固定为内置 7 种之一，选择写入 `ui.language` |
| 插件扩展 | ✅ | 插件 `locales/<code>.json` 继续可用，「跟随系统」也会匹配插件语言 |

### v1.40 · R49 作品导出清理

| 项 | 状态 | 说明 |
|---|---|---|
| 写作导出只带作品 | ✅ | 只扫 `docs/stories/outputs/output`；不再把 `使用说明.txt`/`version.txt`/`.harness`/`.agent_cache` 带进作品文件夹，也不再加一键启动 bat |
| 代码导出过滤 | ✅ | `SKIP_FILES`：version/使用说明/Forgehand.exe/uninstall/config 等不进成果目录 |

### v1.41 · R50 CHG-27F 归并落点

| 项 | 状态 | 说明 |
|---|---|---|
| 1.5M 总闸拆三条 | ✅ | 读取按行窗口分段（2000 行/段、全局行号、version、续读指针）；补全只取光标 ±400 行；高亮改为始终交给 CodeMirror 的 viewport 渲染，不再整文件关掉 |
| compat 仅描述层 | ✅（规格） | 不接 Cordis/Node 运行时，不执行 DSH 插件；文档登记为只读投影边界 |
| 其余 | ✅（规格） | 事件流/按步准入/seam/极简档基线已归并到 CHG-27C/27D/27F 口径，不新增接线 |

### v1.42 · R51 能力清单（capability manifest）

| 项 | 状态 | 说明 |
|---|---|---|
| 只读能力清单 | ✅ | `--capabilities` / `/api/capabilities`：模型端点、各场景/角色工具表、限额、语言、只读插件、mounted 标记、revision |
| UI 入口 | ✅ | 「更多 → 能力清单」弹窗直接看 JSON；不执行插件、不引入 Cordis |
| 高亮 viewport | ✅ | 大文件不再整文件关高亮；Read 分段 / completion 光标附近 / highlight viewport 三条独立 |

### v1.43 · R52 DSH 兼容层（只读）

| 项 | 状态 | 说明 |
|---|---|---|
| DSH skills 只读发现 | ✅ | 扫 `.dsh/skills`、`.agents/skills`、用户目录；解析 SKILL.md frontmatter，当作只读技能清单 |
| DSH 插件登记 | ✅ | 读 `package.json`/`dsh` 字段/`dsh-plugin` 关键字，标记 `cordis-not-executed`，不 import、不执行 |
| 能力清单接入 | ✅ | `/api/dsh` 与 capabilities 的 `compat.dsh`；mounted 明确 `dsh_runtime: false` |
| 运行时边界 | ✅ | 不引入 Cordis/Node/npx；真执行仍走锻匠自己的工具链 |

### v1.44 · R53 开跑前预检

| 项 | 状态 | 说明 |
|---|---|---|
| 无代码项目挡「改代码」 | ✅ | 标题含改/修复/调整/优化等且项目无源码时，开跑前直接报错，不进入 Planner、不花 token |
| 程序目录识别 | ✅ | 工作区只有 Forgehand.exe/config/.harness 时提示「这是程序目录，不是代码项目」 |
| 文案 | ✅ | 报错给出可操作步骤：先选真正的项目根（如含 snake.py/src/snake） |

### v1.45 · R54 一键导出日志

| 项 | 状态 | 说明 |
|---|---|---|
| 一键导出 | ✅ | 「更多 → 导出日志」/ `POST /api/export-logs`：把 app.log、`.agent_logs`、`.harness/events`、任务/进度/课程、脱敏 config、system 信息打成 zip |
| 脱敏 | ✅ | 递归去掉 key/token/password/secret/credential 字段；不含原始 config |
| 位置 | ✅ | 默认桌面，文件名为 `锻匠日志_YYYYmmdd_HHMMSS.zip` |

### v1.46 · R55 写边界与前端任务修复

| 项 | 状态 | 说明 |
|---|---|---|
| 内部状态只读 | ✅ | 模型不能再写 `.harness`/`.agent_cache`/`.agent_logs`/`.git`/`.worktrees`；任务状态只由主程序改 |
| 前端目录可写 | ✅ | Coder/single 增加 `js/`、`css/`、`public/`、`web/`、`index.html`、`package.json`，HTML/JS 任务不再第一笔就被拒 |
| Planner 不再写状态 | ✅ | Planner 可写路径收回为空，拆任务只能走 `propose_subtasks` |

### v1.47 · R57 零干预实测 + 验收质量门

| 项 | 状态 | 说明 |
|---|---|---|
| 零干预项目 | ✅ | 空项目、默认配置、新建任务直接运行：完成 8 个文件并导出（真实模型） |
| 环境探针不算验收 | ✅ | pytest 通过但测试只断言 `shutil.which('node')` 之类 → 判验收失败，不让假作品导出 |
| 单任务预算 | ✅ | 默认 100K → 150K；升级迁移同步，避免贪吃蛇这类一轮就撞线 |

### v1.48 · R58 小白零干预实测

| 项 | 状态 | 说明 |
|---|---|---|
| 空项目零干预 | ✅ | 不预置测试/不调预算直接跑：生成完整 HTML 贪吃蛇（index/css/js）但 150K 预算耗尽被挡 |
| 产物冒烟验收 | ✅ | pytest rc=5/没有用例时，index.html + js/ 存在即按页面冒烟验收，不再卡死 |
| self-proof 收尾 | ✅ | self_proof_failed 但外部验收已通过时按完成收尾；不再让成品停在 blocked |
| 环境探针拦截 | ✅ | 只断言 node/python 版本的假测试不算验收 |

### v1.49 · R59 DSH 式侧栏 + 任务对话

| 项 | 状态 | 说明 |
|---|---|---|
| 侧栏布局 | ✅ | 顶部「锻匠/本地工坊 + 新建任务」、任务/文件/样例/设置快捷导航，卡片式分区 |
| 任务对话 | ✅ | 右侧「对话」页：完成/阻塞后自动补一段完成说明（任务、状态、产物、下一步），可继续追问 |
| 对话接口 | ✅ | `/api/task-summary`（本地生成说明）与 `/api/chat`（基于任务/产物回答） |

### v1.50 · R60 标题/指令分离 + 日志折叠

| 项 | 状态 | 说明 |
|---|---|---|
| 标题 / 指令分离 | ✅ | 标题给用户看（作文题目），任务指令给 AI；新建任务两个输入框 |
| 继续修改 | ✅ | 完成/阻塞后详情页「继续修改」：追加指令生成新一版任务并运行 |
| 日志运行态 | ✅ | 运行时完整日志自动展开、实时追加，上限 3 万行 |
| 跑完折叠 | ✅ | 任务结束自动折叠为摘要（条数/错误/最近阶段），随时「展开全部日志」 |

### v1.51 · R61 首次打开不暴露程序目录

| 项 | 状态 | 说明 |
|---|---|---|
| 初始项目 | ✅ | 便携/安装版没有显式项目时，初始项目改为 `Documents/锻匠工作区`，不再把 exe 所在目录当项目树 |
| 程序目录保护 | ✅ | 用户没选项目时看不到 Forgehand.exe/config/.harness 等内部文件，避免误改 |
| 源码树行为 | ✅ | 开发机/源码运行仍沿用原 workspace 逻辑，不改变测试与 CLI |

### v1.52 · R62 程序目录保护 + 继续修改框

| 项 | 状态 | 说明 |
|---|---|---|
| 程序目录拦截 | ✅ | 即使目录里有源码，只要根目录含 Forgehand.exe 就挡「改代码」任务，要求先选真实项目 |
| 继续修改框 | ✅ | 详情页改为整宽多行输入（最小 96px），下面独立按钮与提示；新建任务指令框同步放大 |
| 对话输入 | ✅ | 聊天输入框 3 行、最小 64px |

### v1.53 · R63 右键打开 + 初始项目

| 项 | 状态 | 说明 |
|---|---|---|
| 右键「用锻匠打开」 | ✅ | HKCU 注册常见代码扩展名，命令 `<exe> --open "%1"`；更多菜单可注册/移除，无需管理员 |
| --open | ✅ | 文件打开其所在目录，目录直接打开；走工作台 |
| 初始项目 | ✅ | 不再默认 `.worktrees` 沙箱，统一 `Documents/锻匠工作区`；程序目录改代码任务直接拒绝 |

### v1.54 · R64 元宝生成的 token_meter

| 项 | 状态 | 说明 |
|---|---|---|
| 新对话生成 | ✅ | 用元宝新建对话，专业任务提示，复制完整模块与测试回本地 |
| src/core/token_meter.py | ✅ | 请求前 reserve、返回后 commit、失败 commit_estimate、reset；中文按字、英文 4 字符≈1 token |
| 集成 | ✅ | loop 预扣改用 TokenMeter.estimate_tokens，中文预算更准 |
| 缺陷修正 | ✅ | commit 超限时先算 base、不再先扣预扣导致状态被吞 |

### v1.55 · R65 余额小鲸鱼

| 项 | 状态 | 说明 |
|---|---|---|
| 余额挂件 | ✅ | 右下角 🐳，点开显示 DeepSeek 余额 / 赠金 / 充值余额 |
| 本次 token | ✅ | 显示本任务已用 / 上限 / 剩余 token；60 秒刷新，点击立即刷新 |
| 今日已用 | ✅ | 按余额下降观测写 `.harness/balance.json`，充值不冲掉消费 |
| 口径 | ✅ | 余额来自官方 `/user/balance`；token 来自任务 `spent_tokens` 与配置 `budget.per_task_tokens` |

### v1.56 · R66 UI 现代化 + 使用说明

| 项 | 状态 | 说明 |
|---|---|---|
| 欢迎页 | ✅ | 三步卡片：打开项目 / 填 Key / 新建任务；含运行、继续修改、状态、省钱的四栏说明 |
| 风格 | ✅ | 背景光晕、卡片圆角/阴影、按钮渐变与焦点环、弹窗毛玻璃、大标题 |
| 使用说明 | ✅ | 重写 packaging/使用说明.txt：标题/指令、运行/拆分、对话、鲸鱼、日志、故障排查 |
| 构建 | ✅ | build_exe.ps1 改为复制 packaging/使用说明.txt，不再写旧版 heredoc |

### v1.57 · R67 元宝工作台首页 + 主视觉

| 项 | 状态 | 说明 |
|---|---|---|
| 工作台首页 | ✅ | 新的默认首页：Hero、4 统计卡、最近任务、快捷模板、提示卡；点任务直达对话 |
| 主视觉 | ✅ | 元宝生成的 16:9 锻炉+鲸鱼图，去底部水印，经 `/api/hero` 提供 |
| 快捷开始 | ✅ | 贪吃蛇/个人主页/小小说/数据分析模板一键填入标题+指令 |
| 接入 | ✅ | 元宝生成的 HTML/CSS 组件（fh- 前缀）已接入；首页数据实时来自 state |

### v1.58 · R68 锻匠主题 + 执行轨迹

| 项 | 状态 | 说明 |
|---|---|---|
| 锻匠主题 | ✅ | 去掉鲸鱼视觉；元宝重生成铁砧/锻锤/火星主视觉；主色改熔金橙；侧栏改成工具架式扁平分区 |
| 执行轨迹 | ✅ | 新「执行轨迹」页：每步说明、工具、参数、输出、耗时、成功/失败，可逐条展开 |
| 轨迹来源 | ✅ | `.harness/trace/<task>.jsonl`；工具执行前记意图，执行后记参数/输出，`/api/trace` 返回 |
| 日志 | ✅ | 空日志默认收起；跑完折叠，展开看全部 |

### v1.59 · R69 主视觉融合 + 接手大项目

| 项 | 状态 | 说明 |
|---|---|---|
| 主视觉 | ✅ | 铁砧图改为 Hero 全幅背景，左右渐变融入页面，不再是小卡片贴图 |
| 主题 | ✅ | 新增「熔炉 / 钢青 / 宣纸」三套主题，保留深/浅/暖；外观里切换 |
| 版面 | ✅ | 统计条改为工业风细线分栏，减少卡片堆叠 |
| 接手已有项目 | ✅ | 入职体检：只读扫描文件/语言/入口/测试，弹窗展示；任务自动注入项目结构 |
| 大项目 | ✅ | 文件>4000 只给入口与警告，提示先读入口/测试、小步改，不整包重读 |

### v1.60 · R70 通用主题 + 主题选择器

| 项 | 状态 | 说明 |
|---|---|---|
| 通用主题 | ✅ | 深色（中性蓝）、浅色（白底蓝）、暖色，不再被熔炉橙绑死 |
| 锻匠主题 | ✅ | 熔炉 / 钢青 / 宣纸三套品牌主题 |
| 选择器 | ✅ | 外观里分组下拉 + 六格主题卡；选择即时生效并记忆 |
| 首页适配 | ✅ | 深/浅色下工作台、Hero 渐变、面板和文字同步换色 |

### v1.61 · R71 AI 大项目检索

| 项 | 状态 | 说明 |
|---|---|---|
| 搜索工具 | ✅ | 元宝生成 `src/core/code_search.py`；新增 Agent 工具 `search_project`，按关键词/符号返回 文件:行:内容 |
| 工具注册 | ✅ | 所有读/改角色可用；先搜索定位再读文件，避免大项目整包读 |
| 大项目提示 | ✅ | system prompt 与项目地图都要求「先 search_project，再 read_file」 |
| 测试 | ✅ | 8 个检索测试 + 工具注册测试 |

### v1.62 · R72 VS Code 式快速打开

| 项 | 状态 | 说明 |
|---|---|---|
| 快速打开 | ✅ | Ctrl+P 调出面板，模糊匹配项目文件，↑↓/Enter 打开 |
| 全局搜索 | ✅ | Ctrl+Shift+F 搜索代码内容，结果 文件:行:文本，Enter 跳行 |
| 多文件标签 | ✅ | 打开文件进标签栏，可切换/关闭，最多保留 20 个 |
| 元宝 | ✅ | 文件索引/模糊评分/大纲模块由元宝生成；我修了模糊评分、JS 行号与测试 |

### v1.63 · R73 动态工作台 + 崩溃修复

| 项 | 状态 | 说明 |
|---|---|---|
| 崩溃修复 | ✅ | 启动崩溃定位为 tcl86t.dll：移除 Tk 进度窗，只用 PyInstaller splash，不再起第二个 GUI 线程 |
| 动态首页 | ✅ | 火星粒子 Canvas、鼠标视差、Hero 文案轮换、实时任务/步骤条、动态统计 |
| 大项目验证 | ✅ | 元宝生成 15 文件记账项目；Forgehand 索引/快速打开/搜索/大纲/项目地图均可读，pytest 23 项全绿，CLI 可运行 |

### v1.64 · R74 多 Agent 兜底 + 静态页动态化

| 项 | 状态 | 说明 |
|---|---|---|
| 多 Agent 兜底 | ✅ | Planner 空手时自动建 Coder→Tester→Reviewer 三子任务，不再整条流水线 blocked |
| 角色验收 | ✅ | Coder 只实现、不在自己这步跑 pytest；Tester/Reviewer 负责验收，避免互相卡死 |
| 流水线测试 | ✅ | 模拟 Planner 空手 + 标准三角色，父任务最终 done |
| 动态首页 | ✅ | 火星粒子 Canvas、鼠标视差、文案轮换、实时任务/轨迹条 |
| 崩溃 | ✅ | 移除 Tk 启动窗，修 tcl86t.dll APPCRASH |

### v1.65 · R75 多 Agent 真实流水线

| 项 | 状态 | 说明 |
|---|---|---|
| Coder 写权限 | ✅ | 代码项目可写任意项目目录（ledgerkit/、backend/ 等）；tests/ 仍只归 Tester |
| Coder 已写入继续 | ✅ | self_proof/stalled 但已有有效写入时，Coder 收尾交给 Tester，不丢代码 |
| 真实流水线 | ✅ | ledgerkit 增加 export：Coder/Tester/Reviewer 全部 done，父任务 done，pytest 39 项全绿，导出 21 文件 |

### v1.66 · R76 响应速度与错误率

| 项 | 状态 | 说明 |
|---|---|---|
| 文件索引缓存 | ✅ | quick_open 按根目录 mtime 缓存 3 秒，大项目重复快速打开不再每次全量 walk |
| 项目地图缓存 | ✅ | project_map 缓存 5 秒，减少每轮 prompt 重扫 |
| 轨迹缓存 | ✅ | trace 按文件 mtime+size 缓存，执行轨迹刷新不再重复读全 JSONL |
| 前端轮询 | ✅ | 页面隐藏时停止 state/logs/events/trace/balance 请求；重新可见立即刷新 |
| 错误兜底 | ✅ | HTTP 接口未预期异常统一转 JSON 500 并写 ui_error，不再让界面连接失败 |
| 崩溃日志 | ✅ | exe 启用 faulthandler，原生崩溃写 .harness/faulthandler.log |
| 多 Agent | ✅ | 真实 pipeline 跑通 Coder/Tester/Reviewer；Coder 可写任意项目目录、已写入后不丢 |

### v1.67 · R77 审核落盘 + 执行恢复

| 项 | 状态 | 说明 |
|---|---|---|
| 审核报告 | ✅ | Reviewer 的 verdict/coverage/findings/verify_output 落 `.harness/reviews/<task>.json`，详情页「审核报告」可看 |
| 外部验收优先 | ✅ | Coder 自证失败但有写入或外部验收通过时继续交 Tester，不丢实现 |
| 启动恢复 | ✅ | 上次进程遗留 in_progress 启动时恢复，不再永久“运行中” |
| 错误兜底 | ✅ | HTTP 未知异常统一 JSON 500 + ui_error；faulthandler 崩溃日志 |

### v1.68 · R78 重新验收

| 项 | 状态 | 说明 |
|---|---|---|
| 重新验收 | ✅ | blocked 任务可重跑外部验收；通过后 done，并结算父任务，不必整条重跑 |
| 同步状态 | ✅ | 重新验收后把任务表同步回 UIServer，界面立即看到 done |

### v1.69 · R79 exe 实测 + BOM 修复

| 项 | 状态 | 说明 |
|---|---|---|
| exe 实测 | ✅ | 安装版跑真实任务：加 mul、补测试、pytest 2 passed、任务 done，无崩溃 |
| BOM 修复 | ✅ | apply_patch 用 utf-8-sig 读取，带 BOM 的文件可局部修改，不再被迫整文件重写 |

### v1.70 · R80 Diff 审阅

| 项 | 状态 | 说明 |
|---|---|---|
| 基线 | ✅ | 任务第一次改文件前保存原始内容到 `.harness/versions/<task>/_baseline/` |
| 红绿 Diff | ✅ | 任务详情「审阅改动」展示 added/modified/deleted 的 unified diff |
| 接受/拒绝 | ✅ | 接受保留；拒绝按基线回滚并在 UI 二次确认 |
| 边界 | ✅ | 只回滚本任务基线覆盖的文件，不碰其他文件 |

### v1.71 · R81 通用多轮对话

| 项 | 状态 | 说明 |
|---|---|---|
| 直接对话 | ✅ | 不选任务也能发消息，后端走通用助手，不强制任务上下文 |
| 多轮历史 | ✅ | 前端维护 chatThread，后端接收最近 20 条 user/assistant 历史 |
| 任务对话 | ✅ | 任务上下文 + 历史同时注入，完成说明也作为对话的一部分 |
| 新对话 | ✅ | 左侧会话列表 + 新对话清空，直接开始聊天 |
