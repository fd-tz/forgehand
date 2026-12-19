# Forgehand（锻匠）

> **Forgehand（锻匠）：本地优先、写验分离的 Python 多智能体编程工作台。**
>
> 让 AI 在你自己的电脑上读项目、改文件、跑测试，而不是只在聊天框里贴代码。

- Windows 桌面程序，单文件安装包；
- 用户自带模型 Key（默认 DeepSeek，兼容 OpenAI 接口）；
- 代码、任务、日志保存在本机；
- 项目核心源码可见，当前使用 **MIT License**（可商用，保留版权与许可声明即可）。


## 版本选择

**当前仓库是稳定版。** 想尝鲜新架构（C# + C++ + Python、LSP、语言补全插件），请去测试仓库；测试版稳定性较差，不建议生产使用。

| | 稳定版（当前仓库） | 测试版（新仓库） |
|---|---|---|
| 仓库 | **fd-tz/forgehand** | [fd-tz/forgehand-v3](https://github.com/fd-tz/forgehand-v3) |
| 最新版本 | `v2.4.3` | `v3.0.0-dev.8` |
| 稳定性 | 稳定 | **较差** |
| 适合 | 日常使用、正式项目 | 尝鲜、测试、反馈问题 |
| LSP / 语言补全 | 无 | 有 |

**稳定版下载：** [v2.4.3](https://github.com/fd-tz/forgehand/releases/tag/v2.4.3)

**测试版直达：** [v3.0.0-dev.8](https://github.com/fd-tz/forgehand-v3/releases/tag/v3.0.0-dev.8)

> 测试版不会顶掉本仓库的稳定版；两个版本分仓库发布。

---

![工作台](docs/workbench-forge.png)

## 它是什么

输入一句话，锻匠会把它拆成任务，按角色串行执行：

```text
Planner 规划 → Coder 实现 → Tester 验收 → Reviewer 审查
```

关键不是“让模型一次写完”，而是：

- Coder 不自己给自己判分，验收交给外部命令；
- 文件读写被限制在当前项目内；
- 每次修改留下执行轨迹、审核报告和可回滚的版本；
- 失败会停在明确原因上，不无限重试烧钱；
- 临时模型/网络错误自动重试，确定性错误直接停。

## 它不是什么

- 不是完整 IDE：没有 LSP、调试器、多语言工程系统；
- 不是云端 Agent：不替你托管 Key，也不把代码上传到平台；
- 不是“全自动无需人”：重要结果仍建议人工复核；
- 插件第一版**只读**，不执行第三方代码；
- DSH 兼容只到 L1/L2：能发现并启用 skill，不运行 Cordis/Node。

## 快速开始

### 安装版（推荐）

1. 运行 `Forgehand-Setup.exe`；
2. 首次启动填写自己的模型 API Key；
3. 默认项目自动创建在 `桌面\锻匠工作区`；
4. 在「新建任务」里写标题和指令，点运行。

安装包与示例插件见发布渠道；源码构建见下文。

### 源码运行

```bash
git clone https://github.com/fd-tz/forgehand.git
cd forgehand
python -m pip install -e ".[dev]"
python -m src.main --ui
```

要求 Python 3.10+。首次运行会生成 `.harness/`，缺 Key 会提示填写一次。

常用命令：

```bash
python -m src.main --status      # 看任务状态
python -m src.main --menu        # 终端菜单
python -m src.main --all         # 连续推进到阻塞/完成
pytest tests -q                  # 跑验收测试
```

## 三个典型用法

**1. 从零做一个小作品**

> 做一个贪吃蛇小游戏，用 HTML/CSS/JS 实现，带键盘控制和计分。

锻匠会先拆页面骨架、逻辑、渲染，再补测试并验收；完成后可以直接看作品、打开文件夹或继续追问。

**2. 接手已有项目**

打开已有项目目录，先说清楚要改什么、验收标准是什么。代码任务会先做项目结构体检，再小步修改；不会一上来重写整个仓库。

**3. 普通 AI 对话**

不建任务也可以直接聊；输入框旁点 ⚒ 可以把当前这句话直接变成任务执行。对话历史会保存到本地。

## 和常见工具的区别

| | 聊天式 AI | IDE 内 Agent | 锻匠 |
|---|---|---|---|
| 真正读写项目 | 通常不能 | 能 | 能 |
| 外部验收 | 无 | 取决于插件 | 强制跑 pytest/ruff |
| 多角色分工 | 无 | 通常单 Agent | Planner/Coder/Tester/Reviewer |
| 执行过程可查 | 只有回答 | 部分 | 轨迹 + 审核报告 |
| 本地数据 | 上传云端 | 混合 | 默认全本地 |
| 插件执行 | 不涉及 | 扩展生态 | 第一版只读，先保安全 |

它不是要和 VS Code 抢编辑器，定位是“把一段需求在本机跑成可验收结果”的任务工坊。

## 核心机制（不展开）

- **任务 DAG**：子任务按依赖串行，父任务等全部子任务完成才收尾；
- **写权限隔离**：Coder 不能写 `tests/`，测试文件归 Tester；
- **外部验收**：pytest/ruff 真实执行，失败证据回灌模型；
- **预算护栏**：按任务/轮次/步数/费用止损，先给证据再停；
- **版本与 Diff**：每个任务有基线和版本，支持红绿审阅与回滚；
- **本地 API 鉴权**：发布版 `/api/*` 需要页面随机 Cookie/Token，裸调 403；
- **插件安全**：ZIP 临时解压，防穿越/软链/炸弹，官方包 RSA 验签，第三方包红色警告；
- **会话持久化**：通用对话落盘，多轮历史不靠页面内存。

更深的实现笔记在 `docs/`，不在 README 里展开。

## 工程规模

统计口径：全仓 `.py`，排除 `.git/.venv/dist/build/__pycache__`；行数按 UTF-8 `splitlines()` 计。

- 全仓 243 个 Python 文件；其中 `src/` 112 个、21,521 行，`tests/` 123 个、12,476 行；
- 945 项测试，覆盖路径/权限/沙箱/预算/插件/文档守卫；
- 文档里的代码片段全部从源码自动抽取，单段超 60 行会截断；
- Windows 资源限制用 ctypes 调 Job Object，不依赖 pywin32。

测试体量比源码小不了多少，但这不是“功能多”，而是把边界写成了可执行断言。

## 当前完成度

| 能力 | 状态 |
|---|---|
| Windows 安装包 / 便携版 | ✅ |
| 多角色任务流水线 | ✅ |
| pytest/ruff 外部验收 | ✅ |
| 执行轨迹、审核报告、Diff 回滚 | ✅ |
| 通用对话 + 历史持久化 | ✅ |
| 插件市场（只读） | ✅ |
| 插件 RSA 验签 | ✅ |
| DSH skill 发现/启用 | ✅ L1/L2 |
| LSP / 调试器 | ❌ |
| 插件代码执行 / Cordis/Node | ❌ |
| macOS / Linux 桌面版 | ❌ 未验证 |

## 安全边界

- 文件读写限制在项目目录，内部状态目录（`.harness` 等）不可由 UI 直接写；
- 发布版本地 API 有随机 Token/Cookie，但 WebView/浏览器仍应只在本机使用；
- 插件第一版不执行 `main.py`、不执行 `install.bat`；
- 官方插件用 RSA PKCS#1 v1.5 + SHA-256 签名，私钥不随发布包分发；
- 验收命令有 argv0 白名单，但不是完整 OS 沙箱；
- 内容型任务无自动验收命令时按“检测到产出”收尾，建议人工复核。

## 测试与构建

```bash
pytest tests -q
ruff check src tests --select F401,F841,E722
python docs/build_intro_pdf.py     # 重建项目介绍 PDF
```

打包：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
powershell -ExecutionPolicy Bypass -File packaging\build_installer.ps1
```

## 目录

```text
src/        Python 引擎、工具层、Web 工作台
tests/      单元/回归/文档守卫
docs/       设计文档、评审材料、项目介绍 PDF
packaging/  PyInstaller、安装器、签名工具
plugins_samples/  三个已签名示例插件
```

## 成本口径

最新真实任务（2 次调用、3,462 total tokens、缓存命中 54.85%）实际花费 **¥0.002044**，折合 **¥0.5905 / 百万总 token**。

> 这是**单任务样本，不是均价**，也不能直接和竞品按百万 token 的报价做倍数比较。

这是本机单任务实测，不是竞品对比，也不代表所有任务均价。计费假设、公式和复现命令见 [docs/成本与实测.md](docs/成本与实测.md)。

## 许可证

**MIT License**

允许个人和公司使用、修改、分发、商用、闭源分发和再许可，只需保留版权声明与许可声明。

这意味着：可以拿去商用，也可以套壳发布；MIT 不限制这些。保留 `LICENSE` 和版权声明即可。

全文见 [LICENSE](LICENSE)，或 <https://opensource.org/licenses/MIT>。

## 反馈

优先加 QQ：`2668552318`。小号，不定时看，不保证每条都回。

GitHub Issues 只作归档，不保证查看。请不要发 API Key、账号密码或完整私钥。

项目仍在早期，1.0 之前接口和行为可能变化；以仓库代码和实测结果为准。

---

## 相关仓库

- 稳定版（本仓库）：[fd-tz/forgehand](https://github.com/fd-tz/forgehand)
- v3 测试版（新架构）：[fd-tz/forgehand-v3](https://github.com/fd-tz/forgehand-v3) · **稳定性较差，仅测试**
