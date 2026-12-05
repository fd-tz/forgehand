# Forgehand（锻匠）· 本地优先的多智能体编程工坊

> v2.4 设计 · P3–P4 阶段增补
> 本地优先 · 用户自带 Key · 作者零运行成本

一个让 AI 在隔离工作区里真实读写文件、跑测试、改代码的系统。
旧名 **Agent Forge** 仍作为命令别名保留，已有脚本与钥匙串记录不会失效。

---

## 界面语言与模型

- 内置 7 种界面语言：简体中文（默认）、English、日本語、한국어、Español、Français、Deutsch；header 右上角下拉切换。
- 对话模型可自选：DeepSeek（默认）/ OpenAI / 智谱 / 通义 / Kimi / 自定义，任何 OpenAI 兼容端点 + Key 即可；插件语言包可继续扩展语言。

## 快速开始

```bash
# 1. 安装（Python 3.10+）
pip install -e ".[dev]"

# 2. 直接跑（首次会自动生成配置与 .harness；缺 Key 会提示填写一次）
python -m src.main "做一个贪吃蛇"
```

就这两步。第一次运行会在终端里问一次 API Key（只存本机，不回显），
之后不再问；配置、任务文件、经验库都会自动补好，不再需要先跑 `--init`。

其他常用操作：

```bash
python -m src.main                    # 直接进工作台窗口（GUI 优先，无终端菜单）
python -m src.main --menu             # 想用终端菜单时加它
python -m src.main --read-project     # 只读看当前项目（不跑模型、不要 Key）
python -m src.main --status           # 看任务状态（含最近三轮记忆）
python -m src.main --all              # 连续推进直到阻塞或完成
```

工作台三块视图共用同一份事件流：

- **编辑器**（左树 / 中间编辑 / 本地诊断）；
- **变更流**：每条 tool_call 一行（seq / 轮 / kind / file / +N -M / hole / dup）；
- **素材**：`assets/` 缩略预览（图片走 `/api/raw`，只允许图片类型）。

底部状态栏给项目 / 任务 / 运行状态 / 记忆计数 / token·命中·花费；
右下角还有「最近轮次」（`views/rounds.jsonl` 的一行摘要）。

脚本 / CI 里没有终端时不会弹提示，用环境变量或提前写入 Key：

```bash
export FORGEHAND_DEEPSEEK_KEY=sk-xxxxxxxx
# 旧名仍兼容：export AGENTFORGE_DEEPSEEK_KEY=...
# 或：echo 'sk-xxxxxxxx' | python -m src.main --set-key
```

也可以先自检环境：`python bootstrap.py`

---

## 独立窗口与打包成 exe

工作台不再依赖浏览器：`--ui` 会在**自己的窗口**里打开（Windows 走
WebView2，pywebview 驱动；窗口有标题栏、能缩放，没有地址栏）。

```bash
python -m pip install -e ".[desktop]"   # 装 pywebview（WebView2 是系统组件）
python -m src.main --ui                 # 独立窗口
python -m src.main --ui --window app    # 强制走 Edge --app 兜底
```

三档窗口实现（`src/core/desktop.py`）：

| 档 | 依赖 | 说明 |
|---|---|---|
| `webview` | pywebview + WebView2 运行库 | 首选；真独立窗口，零浏览器依赖 |
| `app` | Edge / Chrome | 兜底；仍是浏览器进程，会明确提示 |
| `browser` | 默认浏览器 | 最后兜底，会打印降级警告 |

打包：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
dist\Forgehand.exe --version
```

**默认产出单文件版** `dist\Forgehand.exe`：可以放在中文路径、D 盘或 U 盘，
双击直接进工作台；打不开时跑 `Forgehand.exe --diagnose` 生成诊断报告。
需要启动更快的目录版时加 `-Folder`（必须整个文件夹一起拷）。

**发给普通用户：只发 `dist\Forgehand-Setup.exe`**（安装向导，单文件）。

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_installer.ps1
```

用户双击后按向导走：选目录 → 快捷方式 → 安装 → 完成；免管理员，默认装到
`%LOCALAPPDATA%\Programs\Forgehand`，也可选 D 盘；卸载走「设置 → 应用 → 锻匠」。

> **别在项目目录里直接运行 exe**：项目文件夹带低完整性沙箱 ACL，从里面启动
> 会没有权限解压运行库（`[PYI-…] Could not create temporary directory!`）。
> 直接双击 `dist\启动.cmd`（自动拷到桌面再启动），或手动把 exe 拷到桌面 / D 盘。

打包后的关键约定（细节见 `packaging/README.md`）：

- 可写根 = **exe 所在目录**（config.json / .harness 都在旁边），
  只读资源从包内读取 —— onefile 的临时目录每次启动都变，不能往那写。
- 验收命令用**本机 Python**（`config.runtime.python` → 项目 `.venv` →
  PATH → `py` 启动器），不把 pytest / ruff 打进 exe。
- 首次运行会把场景模板播种到 `.harness/prompts/`，之后可直接改。
- **GUI 优先**：双击 / 不带参数直接进工作台窗口，控制台窗口自动隐藏；
  从 cmd 启动则保留控制台。`--menu` 回终端菜单。
- **路径兼容**：单文件版会把运行库解到 `%TEMP%` 的 ASCII 目录，所以装在
  中文路径 / D 盘都能用；目录版遇到中文路径时会复制 `pythonnet` 运行库到
  `%LOCALAPPDATA%` 再加载，失败才降级 Edge `--app`。

---

## 上下文记忆（v1.8）：原文全存，摘要只是可丢弃的视图
```
.harness/
  events/<task>.jsonl     append-only 事实来源（唯一、不可变，一行一个工具事件）
  views/rounds.jsonl      一级视图：一轮一行、几十字 + 段序列 + +N -M + hash
  views/project.md        二级视图：全局总结，版本化、有硬上限、只在变化时追加
  index.json              seq / 文件指纹 / chunk 位置
  chunks/<chunk_id>.txt   长文件切块（按需回读）
```

- **不调模型写摘要**：一轮的一行摘要是从已有结构化事件本地拼的（段序列 / delta /
  最后 thinking ≤200 字 / expected-actual / hole / 指纹）。多调一次就是 3.7 秒。
- **摘要不回写 messages**：compact 只是"另一种视图"，不再改历史 —— 回写会多一个
  改写点，孤儿 tool 消息那类断链会换个位置复发。
- **全局总结不进 system**：只写 `.harness/views/project.md`，需要时由人/工具读。
- **按需回读**：`read_round(round)` 只取那一轮；`read_chunks(chunk_id)` 取一块。
  回读记一次 READ、吃 dup 判定、计入段序列 —— 否则能变相绕过 12 组护栏。
- **主动读不再绕 ext**：`read_file` 直接给全文（支持 `start`/`end` 行范围）；
  超过 12000 字符才按行切块。只有**被动结果**（run_tests 长输出、read_project）
  才外置到 `.agent_cache`，需要时再取回。

删掉 `views/` 即可从事件重放重建（`memory.rebuild_views`），原文一点不脏。

---

## 链尾投影 / 插件（PLG-01/02/03）

- 任务详情「投影」：同一份成品输出网页 / A4 打印 / 数字屏三视图，只读不改工作区。
- 资源库接入/移除会写 `[plugin]` 事件，回放在 `[core-step]` 之外单独显示。
- 端点 Profile：`endpoint_profiles` 保存/启用命名端点，只换 base_url/model；默认不预置。

## 看作品 / 作品预览

- 任务详情「看作品」：有 HTML 就开网页预览；写作任务在右侧直接显示 `article.md/.txt` 正文（README 不当作品）。

## 版本历史 / 回滚（v2.1）

- 每次有效写入自动存一版（最近 30 版），任务详情「版本历史」可查看并一键回滚；回滚只覆盖任务工作区文件。

## 止损（v1.9）：先给证据，再收尾

- **主刹车是 `stalled`**：连续 8 步没有有效写入就触发（`STALL_DRY_STEPS=8`）；`loop_detected` 退回
  36 次同类动作的保险丝（v1.4 实测它一次都没触发）。
- **有效写入按净 delta 算**：同一文件本轮 `+N -M` 相抵后仍非零才算；
  `_selfcheck_* / _tmp_* / probe_*` 这类探针文件一律不算 —— 写完自检脚本又删掉
  的"零改动 8 步"不会再被当成有进展。
- **软止损**：第一次 stalled 不直接 finish，而是注入病历单 + 要求模型在
  `intent` 里交 `target_file / change / evidence`，放行一小（≤12 次调用）；
  交不出或继续空转 → `self_proof_failed` 硬止损，快照里留下自证记录。
- 所有止损路径都写快照；READ / VERIFY / CLEAN 也带 `file`，delta 统一按字节。

## 编辑器与首次引导（v1.10）

- **首次打开自动弹使用说明**（选项目 / 填 Key / 建任务 / 面板操作 / exe 位置），
  顶栏「使用说明」可随时重开。
- **面板可拖拽、可收起、可全屏**：侧栏与日志之间拖分栏线；「侧栏」「日志」
  收起；「全屏」让编辑器占满（Esc 退出）；布局记在 localStorage。
- **代码渲染**：语法高亮（Python/JS/JSON/MD/HTML）、行号、折叠、活动行、
  括号匹配、诊断行标记；`解释` / `修复建议` 按需点一次才调模型。
- **VS Code 式编辑层**：本地打包的 CodeMirror 5（`/static/`，不连 CDN），
  光标/选区/撤销原生可靠；光标旁的变量会在全文高亮同名出现（最多 400 处）；
  `Ctrl+Z/Y` 撤销重做、`Ctrl+F` 查找、`Ctrl+G` 跳行、`Ctrl+/` 注释、
  `Ctrl+D` 复制行、`Tab / Shift-Tab` 缩进、括号自动闭合。
- **解释/修复在右侧面板**：不浮层遮代码；修复走结构化 `edits`，只替换命中的那几行。
- **程序内运行**：编辑器工具栏「运行」跑当前 `.py`（30s 超时）、「跑测试」跑
  `pytest -q`（180s），输出/退出码/耗时显示在右侧「运行结果」。
- **本地补全（不调模型）**：按语法上下文给候选 —— 当前函数的参数/局部变量、
  文档里的变量与函数名、导入的模块名、`os.` / `Path.` 这类**库成员**、内置函数；
  `import` / `from ... import` 位置只给模块名，字符串与注释里不弹，
  对象类型不明时**不乱补**。`↑↓` 选择、`Tab / Enter` 采纳、`Esc` 关闭、
  `Ctrl+Space` 手动打开。不花 Key、不占 token、断网也能用。
  模型补全接口保留但默认关闭（`holes.INLINE_COMPLETION`）。

---

## 三条重要声明

1. **平台**：Windows / Linux / macOS 均可运行，沙箱能力分三档（见 `CommandResult.backend`）：

   | backend | 平台 | CPU | 内存 | 进程数 | 超时 | 输出截断 |
   |---|---|---|---|---|---|---|
   | `rlimit` | Linux / macOS | 生效 | 生效 | 生效 | 生效 | 生效 |
   | `job` | Windows（Win10 1607+） | 生效 | 生效 | 生效 | 生效 | 生效 |
   | `timeout-only` | Windows 降级 | — | — | — | 生效 | 生效 |

   Windows 用 **Job Object** 实现真实限流（`ctypes` 直调 Win32 API，**零第三方依赖**），
   不再依赖装不上的 pywin32。降级是**可见的**：`limits_enforced=False` + `degraded_note` 给出原因。
2. **费用**：token 费由你自带的 Key 承担。所有能力都在本地跑，**不做云端托管、不做分享链接**，成果只导出到本机桌面。
3. **能力**：自我迭代是作者的开发工作流，**不是面向用户的功能**。合并与 push 永远由人工完成，系统不会自动 push。

---

## 它怎么工作

```
Ralph 外循环（任务级接力，跨轮持久）
  └─ 读 tasks.json / progress.md / lessons.md
     └─ 单 Agent 执行一轮（上下文每轮清零）
        ├─ LLM 输出 JSON 工具调用
        ├─ 工具层执行：路径白名单 + 写权限 + 沙箱资源上限
        ├─ 超 2000 字的结果外置到 .agent_cache，历史只留摘要+路径
        ├─ 预算护栏：token / 轮次 / 连续同错 / 按次调用
        └─ 跑验收命令 → 通过才标 done
     └─ 轮末写 progress.md + 一条 lessons.md，然后丢弃上下文
```

关键设计（都是踩过坑才定的）：

| 设计 | 防的是什么 |
|---|---|
| 任务只能改状态，不能删、不能改描述 | Agent 把难题"改没" |
| 缓存键含文件内容指纹，不只 git HEAD | 改了文件没 commit → 静默读到旧代码 |
| 工具结果超阈值外置 | 上下文爆炸、token 飞涨 |
| 预算护栏 abort 给结构化原因与建议 | 用户只看到"任务失败" |
| 写权限由工具层硬拦截 | 靠 prompt 自觉不可靠 |
| 预算按输入输出分账计价 | 只报 token 数，用户没法换算成钱 |
| 预算用到 80% 软预警 | 只有撞墙才说，用户事后才发现 |
| 成果复制到桌面展示区 | 直接把工作区设桌面会让沙箱白名单覆盖整个桌面 |
| 续跑需人工显式发起 | 自动续 = Agent 能给自己加预算，护栏形同虚设 |
| 角色从任务 assignee 读取 | 全局 role 会让不同任务的角色串味，写验分离失效 |
| 串行顺序由依赖链强制 | 靠"谁先写进文件"排序，一次重排就全乱 |
| 验收 = pytest + ruff + AI 垃圾代码检查 | 只跑 pytest 只能证明能跑，挡不住为消告警而写的死代码 |
| 联网检索按次计费、单独计数 | 它不耗 token 但耗钱，token 护栏管不住 |
| 网页正文外置 + 注入防护包裹 | 网页是最容易被注入的内容来源 |

---

## P3 增补（设计与成本效率）

### 1. Prompt 前缀缓存

system prompt 现在按"稳定规则层 → 动态任务层"排序：角色定义、工作方式、
文件拆分、输出格式在前；任务标题、验收标准、历史经验、续跑说明统一放在
`## 当前任务` 之后。服务端按前缀逐字节缓存，动态字段越靠后，命中的稳定前缀越长。
`user` 消息也不再重复一遍验收标准。

### 2. 素材层：给路径，不给像素

- `assets/` 已加入 single / Coder 的写权限，图片、模型、音效都可以落在这里。
- 二进制素材（PNG / JPG / GLB / STL 等）禁止 `read_file`，工具层会直接拒绝；
  代码里按路径引用即可。需要占位图时，写生成脚本再执行，不要把 base64 塞进对话。
- `.obj` / `.gltf` / `.svg` 是文本格式，可以直接 `write_file`。
- 生成即校验：`python -m src.core.artifacts assets/x.png|gif|obj`；
  校验 PNG / GIF 的魔数与尺寸、OBJ 的顶点与面引用。
- 不打开 Blender / Unity 等外部 GUI，也不扫描工作区外的素材。

### 3. 执行节奏：按类分组，不再数 12 步

v1.3 把 `MAX_TOOL_STEPS` 的“数调用次数”换成“数换挡次数”：

- 工具按 `READ / WRITE / VERIFY / FINISH / PLAN / CLEAN` 分类；
- 同类连续 12 次成一组，最多 12 组；
- 连续 3 组全满且同类 → `loop_detected`；12 组用尽 → `group_limit`；
- 同一轮内 `read_file` 按内容哈希判重，内容未变直接回“已在上文”；
- 读到不存在的路径（READ_MISS）必须计次并回明确错误，不能靠“missing 指纹”免检。

### 4. 续跑快照与缓存收尾

- 所有止损都会写 `.harness/snapshots/<task>.json`：段序列、最后 thinking、
  已读路径 + 指纹、写入、最后验收、累计 token。
- 续跑时快照只追加到**末尾 user 消息**，不动 system；B 方案逐条比对文件指纹，
  只作废变化/删除文件对应的引导。
- 每轮外置的 `ext-*.txt` 在轮末清理；新增 `delete_file` 工具，
  不再需要“写空内容假装删除”。
- 导出收敛：子任务不各自导出，根任务等子任务全完成后导出一次。
- `config.rework.enabled=true` 时，Tester 判定实现不过会回炉 Coder 一轮，
  再由新 Tester 复验；最多 `max_attempts` 次，原失败任务标 superseded。
- `.harness/blackboard.md` 三栏（当前结论 / 未决问题 / 下一步接口）由任务收尾
  机械写入，并作为动态层注入下一轮 prompt。
- `.agentignore`（工作区根目录）支持注释、目录后缀 `/` 和 glob；被排除的文件
  不能读、不能写，`list_files` 也不会列出来。
- `.harness/hooks/pre_task.py` / `post_task.py`（也支持 `.bat` / `.sh`）在任务
  前后执行；pre 失败会以 `hook_failed` 止损，post 失败会把任务判为未通过。
- `config.mcp.enabled=true` 时启用本地 MCP：`servers.<name>` 里只写 command /
  args / env，模型只能通过 `mcp_call(server, tool, arguments)` 调用，
  不能自己传命令；二进制内容只回类型，不回 base64。
- **经验库治理**：按预算 / 节奏 / API / 环境 / 验收分类，触发条件不再用任务标题；
  同一规则自动合并 hits，最多保留 20 条，人工注入的规则永久保留。
- **写前语法自检**：`write_file` / `apply_patch` 写 `.py` 前先跑 `ast.parse`，
  语法错误直接返回行号且不落盘，省掉一次模型往返。
- **目录治理**：旧版说明与补丁文本收进 `docs/archive/`，生成型试验品收进
  `.harness/quarantine/`，项目根只保留运行必需文件。
- **本地 Web 工作台**：

  ```bash
  python -m src.main --ui 8787 --project "D:\my-project"
  ```

  浏览器打开 `http://127.0.0.1:8787`：目录选择器可浏览磁盘选项目；
  左侧项目树点击文件直接进编辑器，支持进入子目录 / 新建 / 编辑 / 保存。
  任务按父任务折叠成组，每行有运行 / 续跑 / 编排 / 加指令 / 编辑代码 /
  回炉重造 / 删除（删除会连同子任务归档到 `.harness/tasks_archive.json`）；
  同一任务线回炉最多 3 次，超过会拒绝并提示先看停止原因/手改代码；
  回炉只重写选中的任务及其子任务；选中母任务才重写整棵树；
  历史数据若父任务缺失，会自动补一个占位父任务，不再显示成多个独立根；
  对进程中断后卡在 `in_progress` 的任务，续跑会自动先退回 `pending` 再运行；
  正在跑的任务可点“强制停止”在下一个安全点收尾；停止后即可删除或改跑其他任务，
  运行期间也允许新建任务；
  编辑代码会从标题 / 备注里找 `src/*.py`，找不到时询问路径，文件不存在可直接创建；
  点任务行会从标题里解析 `src/xxx.py` 并自动打开对应文件；
  根任务的“运行 / 先拆分”会先走 Planner 拆分，再执行子任务；
  已有大任务可点“拆分”重新规划。
  顶部有“连续跑待办”和实时 `💸 token | 缓存命中 | 花费` 表；
  顶部“独立窗口”用 Edge/Chrome 的 `--app` 模式打开无地址栏窗口；
  编辑器保存前做本地 `ast.parse` 诊断并显示行号错误，Agent 运行中编辑区只读；
  左侧“API Key”卡片可直接更新 DeepSeek Key，保存到系统钥匙串（失败才降级本地文件），
  页面只显示“已配置 / 未配置”，不回显 Key；
  新建任务可选“代码 / 写作 / 研究 / 自动”，写作类不走 Coder/Tester 流水线；
  任务完成后自动复制到桌面：写作/研究导文档，代码任务导整个项目工作区
  （跳过 .git/.harness/缓存），也可点“导出桌面”手动导出；
  页面配色支持深色 / 浅色 / 暖色，主题色除了取色盘还有 6 个预设色块，
  主按钮、悬停、目录高亮会跟着变；选择会记在浏览器里，可一键恢复默认。
  任务停下时会弹窗说明原因和下一步：硬止损（预算 / 组数 / 步数 / 空转）
  只需点弹窗里的“续跑”；验收失败则引导“回炉重造”，不会让你误点续跑白烧钱。
  Windows 上除了浏览器弹窗，后台还会用置顶的系统原生 MessageBox 提醒；
  点【确定】直接续跑，点【取消】结束不续跑，浏览器最小化也能操作。
  桌面弹窗开启时，浏览器不再重复弹任务停止框；可在
  `config.ui.desktop_notifications=false` 关闭桌面弹窗、改用浏览器弹窗。
  底部日志占满整行，可切“全部 / 仅看错误”、清屏。
  只监听 127.0.0.1，文件 API 被限制在所选项目目录内。

### 5. 运行中暂停 / 补充指令

任务在前台跑时，另开一个终端：

```bash
forgehand --pause                 # 当前步骤结束后暂停
forgehand --instruct "先修渲染"    # 下一步注入一句补充指令
forgehand --continue              # 恢复执行
```

控制信号写在 `.harness/control.json`，不依赖信号或 curses，Windows 同样可用。

### 6. 一键启动与实时日志

- Windows 下双击 `启动.bat` 即可进入菜单；桌面导出区仍由 `export` 负责复制成果。
- 另一个终端执行 `python -m src.main --serve`，浏览器打开
  `http://127.0.0.1:8765` 可边跑边看最新的 `.agent_logs/*.jsonl`；
  端口被占用会自动往后找。

---

## 读取项目（只读）

第一次接触一个项目时，不用逐个打开文件：

```bash
python -m src.main --read-project ./path/to/project
```

输出目录结构、文件大小、关键文件（README / pyproject / package.json…）开头，
以及 Python 顶层类与函数的行号。跳过 `.git`、依赖目录、缓存与 `.env` 等敏感文件。

Agent 侧对应 `read_project` 工具：一次调用看全貌，再精确打开要改的那一段，
比 `list_files` + 多次 `read_file` 省步数也省 token。

---

## 联网检索（Search / Fetch）

已接入 DeepSeek 的 `web_search` / `web_fetch` 两个工具：

- **按次计费，不消耗 token**（5 元 / 1000 次成功请求），走独立的 `billed_calls` 计数与上限。
- **空结果不计费**：Search 无匹配、Fetch 无正文都不算钱，所以"先试一下有没有"是零成本的。
- **`count` 不影响单价**：一次 `count=50` 和 `count=5` 同价，别分两次查。
- **双层限速**：账号级 Search 100 QPS / Fetch 25 QPS，外加 Fetch 的目标域名级限制，客户端已内置串行节流。
- 关闭方式：把 `config.json` 里的 `web.enabled` 设为 `false`，即完全禁外联。

> 提示：在 Harness / Claude Code / Codex 中调用 Search/Fetch，自 **2026-11-01 00:00** 起开始按次计费。

---

## 文档守卫

`docs/Forgehand_项目介绍与代码印证_P4.pdf` 里的**每段代码都从真实源码抽取**，不手工抄写。
手工抄一定会漂移，而这类错误最隐蔽：文档看着没问题，照着做却是错的。

守卫在 `docs/snippets.py`，共五道，任一不满足即 FAIL：

| 编号 | 守卫 | 防的是什么 |
|---|---|---|
| G1 | 锚点存在 | 指定的函数/变量必须找得到，改名或删函数立刻报错 |
| G2 | 片段非空 | 不产出空白代码块 |
| G3 | 长度上限 | 超 60 行则截断并显式标记，防止整文件塞进文档 |
| G4 | HTML 转义 | `< > &` 必须转义，否则破坏页面结构 |
| G5 | 指纹一致 | 源码 sha256 记进 manifest，源码改了而文档没重建即报错 |

```bash
python docs/build_intro_pdf.py     # 抽取 → 填充 → 渲染质检 → 出 PDF
python docs/snippets.py --check    # 只校验：文档有没有过期
python -m pytest tests/test_docs.py -q   # 守卫也已接进测试套件
```

源码一改（改名、删函数、换签名），`--check` 与 pytest 立刻红，
提示你重建文档——而不是等读者照着过期代码做错事才发现。

---

## 目录

```
src/core/      配置 · 模型 · 工具 · 沙箱 · 缓存 · 护栏 · 联网
src/harness/   任务状态机 · 经验库 · Ralph 外循环
src/prompts/   角色 prompt（可自改，需过金标准回归）
src/ui/        终端输出
.harness/      运行时交接文件：tasks.json / progress.md / lessons.md
.worktrees/    隔离工作区（gitignore）
.agent_cache/  外置的大工具结果（gitignore）
tests/         941 项测试（含设计回归与文档守卫）
docs/          素材清单、两份 PDF、文档抽取器与构建脚本
```

---

## 开发顺序（P0 → P4）

- **P0（本版）**：单 Agent + Ralph 循环 + tasks.json + 测试钩子 + 自带 Key + 终端输出 + **Windows 降级支持**
- **P1**：Planner / Coder / Reviewer 三角色，写代码者 ≠ 验收者，worktree 隔离
- **P2（已完成 · 通用化）**：TaskProfile 场景机制落地第二 / 第三个场景
  - 新增 `ResearchProfile`（调研）/ `WritingProfile`（写作）
  - 新增 **LLM-as-a-Judge 验收器**（用模型读要求给文档打分，不只跑命令行）
  - 新增文字 lint（查重复率 / 车轱辘话），与代码 ai-lint 并列
  - 工具注册表拆成"核心工具 + 场景插件"
  - 用法：`python -m src.main --profile writing "写一篇……"`；
    场景随任务存进 `tasks.json`，同一项目里代码任务与写作任务可并存
- **P3**：**① 缓存命中率观测** → **② Prefix Caching** → ③ 批量只读调用 →
  ④ 日志实时化（`--serve`）、开发者模式自迭代、创作者模式、预览、参数面板

  > **顺序不能反**：先让成本可观测，再动优化。否则改完只能靠猜，
  > 而猜错方向的代价是真金白银跑几次任务。
- **P4**：引入 **MCP**（Model Context Protocol），工具层彻底通用化 ——
  任何符合 MCP 的服务（本地数据库、外部 API、浏览器）可直接挂载。

> **交付形态**：本地独立窗口（本地页面 + WebView2 壳，前端不重写）+ APK 补充端
> （只做审批 / 丢任务 / 验收）。云端 Web 线与分享链接已从方向里去掉 ——
> 本地优先，作者零运行成本。

> **已完成 · Windows 完整沙箱**：原 P4 的"Windows 支持"已在 P1 提前完成 ——
> 用 Job Object（ctypes 直调 Win32，零第三方依赖）实现
> CPU 时间 / 内存 / 活跃进程数全生效，不是"降级运行"。

### 成本效率基线：我们付了 5.5 倍单价（实测）

两组实测对照，趋势一致：

| | 主流 harness | 我们 | 差距 |
|---|---|---|---|
| **A 组** token | 1,500,000 | 800,000 | 0.53× |
| **A 组** 花费 | ¥0.17 | ¥0.50 | **2.9×** |
| **A 组** 单价 | **¥0.113 / M** | **¥0.625 / M** | **5.5×** |
| B 组 token | 607,759 | 113,365 | — |
| B 组 花费 | ¥0.12 | ¥0.135 | — |
| B 组 单价 | ¥0.197 / M | ¥1.19 / M | 6.0× |

反过来看更直观：**跑同样的 150 万 token，他们花 ¥0.17，我们要花 ¥0.94。**
按 12 元额度算，他们的效率能跑约 **1.06 亿** token，我们只有约 **1900 万**。

**这不是"优化一点点"，是量级差异 —— 同样的钱能干 5.5 倍的活。**

#### 为什么差这么多

DeepSeek 输入原价约 ¥2/M，**缓存命中约 ¥0.2/M**（约一折）。
对方 ¥0.113/M 比命中价还低，说明其输入 token 绝大部分按命中价（甚至更低）计；
我们 ¥0.625/M 落在原价与命中价之间 —— 典型的**部分命中、部分付全价**。

三条主因，按嫌疑排序：

1. **system prompt 混了动态字段**（主犯）。缓存按前缀**逐字节**匹配，
   只要第 800 个字符变了后面全废。而现在 `task_title`、`acceptance`、
   `resume_note`（"这是第 N 次续跑…"）都混在稳定规则里 ——
   **每次请求都是全新前缀，命中率接近 0**。一轮 12 步就是 12 次付全价。
2. **输出 token 不打折**（次犯，**省不掉**）。缓存只对输入生效。
   我们是写代码（T-003 输出 21,500 token），对方多是读代码 + 跑检查。
   这部分是硬成本。
3. **请求次数多、单次上下文小**。对方 13 次请求装了 607K（≈46K/次）；
   我们单轮 12 步，往返越碎，重发次数越多。

#### 预期收益（保守估计）

只剥离稳定层、命中率提到约 80%：

| 项 | 现在 | 改后（估） |
|---|---|---|
| 输入 91,865 | ¥2/M 全价 | 80% 按 ¥0.2/M |
| 输出 21,500 | ¥2/M | **不变** |
| 单次总计 | ¥0.135 | **约 ¥0.05–0.08（降 40–60%）** |

**到不了对方的 ¥0.113/M** —— 输出那部分硬成本在，而我们天然输出更多。
这是估算，不是承诺。

#### 推进顺序：先观测，再动手

1. **加 `cached_tokens` 观测**（约 30 行，零风险）→ 拿到基线命中率
2. **prompt 分层**（稳定规则层 + 动态任务层）→ 看命中率从 X% 涨到 Y%
3. **批量只读调用**（减往返）→ 最后做

DeepSeek `usage` 里返回 `prompt_tokens_details.cached_tokens`，
解析两行即可在收尾看到：`轮次 1 | token 113365/100000 | 缓存命中 0% | ≈¥0.135`。
**先能看见，才谈得上优化。**

### 向 DeepSeek 工程实践吸取什么（贯穿各阶段）

DeepSeek 能低成本跑通，靠的不是某一项技术，而是**对系统瓶颈的极致拆解**。
这份纪律可以直接搬 —— 但要先分清哪些是模型架构（抄不了）、哪些是工程手法（能抄）。

| DeepSeek 的招 | 性质 | 我们的对应 | 状态 |
|---|---|---|---|
| MLA 压缩 KV Cache | 架构（抄不了） | 上下文外置：长文本落盘，只留摘要 + 路径 | **已做**（降幅 79.5%） |
| MoE 稀疏激活 | 架构（抄不了） | 按角色裁剪工具与经验，只送相关的 | **已做** |
| 纯 RL 而非堆 SFT | 训练策略 | `lessons.md` 从每次失败沉淀可执行规则 | **已做** |
| DualPipe 消除空转 | 集群（抄不了） | 请求节流 + 单写者串行 | **已做**（v1.8.0） |
| 分层存储 | 工程手法 | `.agent_cache/` 外置 + 上下文只留摘要 | **已做** |
| **Prefix Caching** | 工程手法（最值钱） | **prompt 拆两层**：稳定规则层 + 动态任务层 | **待做**（P3 首位） |
| MTP 一次确认多个 | 工程手法 | **批量只读调用**：一次往返拿回多个文件 | **待做**（P3） |

**为什么 Prefix Caching 排第一**：我们每轮都重发 system prompt，而它现在混进了
随任务变的任务标题、随轮次变的续跑提示 —— **每次前缀都不同，缓存永远命中不了**，
等于每轮都在为重复的"角色定义 + 硬规则"付全价。一轮 12 步就是 12 次重发。
把稳定层剥离出来后这部分输入成本可降一个数量级，**且不改变任何执行语义**。

**别提前引入复杂度**：DeepSeek 是 671B 超大规模，分布式优化有回报；
我们是本地工程工具。批量只读调用一上来就做，很可能重演"多对话体总失败"——
**写操作必须保持串行，单写者令牌不能破**。

### 缓存命中率基线：对方 96%，我们此前无从观测

主流 harness 实测**缓存命中率 96%** —— 这解释了前面那组
"150 万 token 只花 ¥0.17"：绝大部分输入按命中价（约一折）计。

我们此前**连这个数都没采**，于是"prompt 分层到底有没有效果"只能靠感觉。
现在已补上观测：

- `llm.py` 解析各家 `usage` 里的命中字段（`prompt_tokens_details.cached_tokens`
  或 `prompt_cache_hit_tokens`），**没有就记 0，不猜**
- `guard.cache_hit_ratio` 算命中率，收尾行直接显示：`缓存命中 80%`
- 每次模型调用另记 per-call 日志（prompt / completion / cached），
  这样能拿 A/B 数据说话，而不是"感觉省了"

**这是 P3 第 ① 项，已完成观测部分。**

### 关于"改成纯英文会不会对 agent 更友好"

结论：**收益有限，且优先级低于"前缀稳定"。分层处理即可。**

| 维度 | 判断 |
|---|---|
| token 效率 | 英文确实略省（中文约 1.5–2 字/token，英文约 4 字符/token），但**只影响 prompt 里那几百 token**，而我们的大头是代码与历史 |
| 模型稳定性 | 训练语料英文占多数，纯英文指令遵循可能略稳；但 DeepSeek 中英双语都强，差距不大 |
| **关键洞察** | **代码本身已经是英文**。对代码任务，prompt 语言只影响"角色/规则"那一小块；真正的大头是代码内容（英文）和任务描述（用户写的中文） |
| 用户体验 | 用户写任务、写验收标准用中文更自然。全改英文等于逼用户翻译 |
| **最大风险** | 若 prompt 改英文而任务内容仍是中文，可能造成输出语言混乱 |

**建议的分层做法**：

- **系统层**（角色定义 / 硬规则 / 工具说明）：可英文化，省 token 且稳定
- **内容层**（任务标题 / 验收标准 / 经验）：保持中文，那是用户输入，不该强制翻译
- **优先级**：`前缀稳定 > 语言`。system prompt 固定住（不论中英），
  缓存就能命中 —— 这比纠结用哪种语言重要得多

**验证方式**：现在有了 `cached_tokens` 观测，可以直接 A/B 测一次中英文 prompt，
用数字决定，不用猜。

### 优化路线（按收益排序，来自离线模拟）

模拟结论：token −73%、费用 −72%、墙钟 −59%（**上限估计**，保守预期是减半）。

| # | 改动 | 收益 | 风险 |
|---|---|---|---|
| 1 | **自适应节流**（3s 固定 → 失败才退避） | 墙钟 −30s/任务 | 极低，**已做** |
| 2 | 工具表按"角色 + 场景"裁剪 | 730→约 400 token/次 | 低 |
| 3 | 一轮执行全部 `tool_calls` + `tool_choice` | 少 2–5 次往返 | 中（改循环） |
| 4 | **`apply_patch`** 替代整文件重写 | 输出 165→33 token | 中（新工具） |
| 5 | 压缩阈值 60K→24K + 接线 `per_call_tokens` | 防长任务爆预算 | 中 |
| 6 | Reviewer 分片上限 / 非 git 回退上限 | 避免巨额审查 | 低 |

**不建议做的**（会反向增加总成本）：
把 `max_context_chars` 压太小 → 模型丢上下文反复返工；
关掉 Reviewer → 质量关静默失效；
简单调小 `MAX_TOOL_STEPS` → 频繁撞 `step_limit` 再续跑，更贵。

### 界面：从主流 harness 吸取的三层信息架构

主流 harness 的界面看着干净，是因为**每块只回答一个问题**：

| 区域 | 回答什么 | 我们的状态 |
|---|---|---|
| 左侧工作区 / 会话列表 | **你在哪** | 已有（菜单第 1 项） |
| 中间轨迹时间线 | **发生了什么** | 已有（`--logs`），但**跑完才渲染** |
| 底部输入 + 状态条 | **当前什么状态** | 已有（过程展示 + token / 花费 / 耗时） |

**真正的差距只有一条：实时。** 要补上就得起本地 HTTP server
（标准库 `http.server` 足够），前端轮询或 SSE 拉最新事件。
它是"另一个进程"，要处理端口占用 —— 与 v0.1 争论过的"双实例"是同一件事。

分两步走，别一次上 Web UI：
① 先把 `--logs` 的成品质量提到那个水平（只动渲染，零风险）；
② 再加 `--serve`：跑任务时顺带起本地 server，浏览器开着看轨迹，
**复用现成 logger 数据，不改循环结构**。

---

## 能力状态：已实现 vs 目标架构

这张表是给"下一轮对话"看的：别再把目标当成现状接住。
口径优先级：**代码实测 > 本 README > 补丁文档 > 旧汇总**。

| 能力 | 状态 | 落点 |
|---|---|---|
| Ralph 外循环 / 任务状态机 / 预算护栏 | 已实现 | `src/harness/loop.py`、`guard.py` |
| 多 Agent 串行编排（Planner→Coder→Tester→Reviewer） | 已实现 | `src/harness/orchestrator.py` |
| Function Calling（官方 tool_calls，一轮内全部执行） | 已实现 | `loop.py` |
| 工具结果缓存 + 外置（ext-*.txt） | 已实现 | `src/core/cache.py`、`tools.py` |
| 本地 Web 工作台 / 实时日志面板 | 已实现 | `src/harness/webui.py`、`core/serve.py` |
| 固定小洞清单（HOLES）与组合闭包 | 已实现 | `src/core/holes.py` |
| tool_call 埋点（kind / dup / delta / hole / hash） | 已实现 | `src/core/instrument.py` |
| 续跑快照（客观 + 引导）/ 结构化病历单 | 已实现 | `snapshot.py`、`bug_report.py` |
| 独立窗口（WebView2，不依赖浏览器） | 已实现 | `src/core/desktop.py`、`src/ui/workbench.py` |
| 打包成 exe（PyInstaller，配置与 exe 同级） | 已实现（构建脚本 + 实机验证） | `src/core/runtime.py`、`packaging/` |
| 三层记忆：事件日志 + 两级视图 + 按需回读（v1.8） | 已实现 | `src/core/memory.py`、`read_round` / `read_chunks` |
| 长文件切块 / 行范围读 / 主动读不绕 ext（v1.8） | 已实现 | `tools.read_file`、`memory.chunk_file` |
| 三层上下文 / `read_chunks` / `index.json` / `global.md` / `history.jsonl` / `chunk_id` | **已实现（v1.8 口径：`events/` + `views/` + `index.json` + `chunks/`）** | `memory.py` |
| 内置编译环境 / WebSocket 事件流 / Electron 独立窗口 / Monaco / Node-TS | **目标架构 · 未实现** | — |
| 第二门语言 / 多语言包 | **目标架构 · 未实现**（先跑通 Python 单闭环） | `core/langprofile.py` 只登记 python |

数字口径：`缓存命中 / token / 轮数`来自运行日志实测；凡是**估算**的提速
（如 20.4×、29.8s/轮）一律标【EST】，不写进 README 当承诺。
所有"省了多少"都要先在 `--cost` 里拿到真实输出。

---

## 许可证

**PolyForm Noncommercial License 1.0.0**

- 允许个人学习、研究、实验、爱好项目和非商业组织使用、修改、分发；
- **禁止任何商业用途**，包括把它打包进商业产品、收费服务、公司内部生产环境；
- 分发修改版时必须保留本协议和 Required Notice；
- 之前已经发布的 MIT 版本（旧提交/旧 Release）无法撤回，但当前及后续代码适用新协议。

协议全文见 `LICENSE`，官方说明：<https://polyformproject.org/licenses/noncommercial/1.0.0>

注意：这是 **source-available（源码可见）** 协议，不是 OSI 定义的开源协议。
