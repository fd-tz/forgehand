# 打包成 exe（Windows）

这一步只回答两件事：**exe 怎么打**、**打完凭什么还能用**。

## 1. 构建

```powershell
# 在项目根目录：默认构建单文件版（推荐）
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
# 目录版（启动略快，但必须整个文件夹一起拷）
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1 -Folder
```

产物：

| 模式 | 路径 | 说明 |
|---|---|---|
| 单文件（默认） | `dist\Forgehand.exe` | 约 48 MB；**放哪都行**：中文路径、D 盘、U 盘 |
| 目录版 | `dist\Forgehand\Forgehand.exe` | 约 26 MB；必须连同 `_internal` 整个文件夹一起拷 |

> 单文件版会把运行库解到 `%TEMP%` 下的 ASCII 目录再启动，所以安装路径含中文
> 也不影响 WebView2（.NET 桥接）加载。**推荐直接发单文件版** —— 用户只要拷一个 exe。
> 目录版只拷 exe、不拷 `_internal` 会打不开，这是 onedir 的固有要求。

图标：构建脚本自动带 `packaging\forgehand.ico`（来自定稿包 06，7 档纯图形）；
页面 favicon 与标题栏用 `src/ui/assets/glyph.png`（定稿包 09）。

首次打开会自动弹**使用说明**（选项目 / 填 Key / 建任务 / 面板拖拽与全屏 /
exe 位置提醒），之后顶栏「使用说明」可重开。

编辑器是本地打包的 **CodeMirror 5**（在 `src/ui/vendor/codemirror/`，
由 `/static/` 提供，不连 CDN）：行号、折叠、括号匹配、活动行、同名变量高亮、
`Ctrl+F` / `Ctrl+/` 都在离线环境可用。补全也是**纯本地**的：按语法给变量/参数、导入模块、库成员（`os.` 只给 os 的成员），
字符串/注释里不补、类型不明不猜；`↑↓`/`Tab`/`Enter`/`Esc`，不调模型、不花 Key。

## 2. 打完必须自检

```powershell
dist\Forgehand.exe --version
```

要能看到四行关键信息：

- **运行形态 = exe（打包）**
- **根目录 = exe 所在目录**（不是临时解包目录）
- **独立窗口 = webview**（没装 pywebview 时会显示 app / browser，见下）
- **验收用 Python = 本机解释器路径**（不是 exe 自己）

打不开时先跑：

```powershell
dist\Forgehand.exe --diagnose
```

会在 exe 旁边生成 `diagnose.txt`（路径 / Python / 窗口后端 / 端口 / 桥接状态），
把它发回来就能定位。GUI 启动失败也会自动写这份报告并弹框。

## 3. 目录约定（为什么要分两个根）

```
<exe 所在目录>/            ← 可写根（app_root）
  Forgehand.exe
  config.json              ← 首次运行生成 / --init
  config.example.json
  .harness/                ← 任务、经验、快照、prompts
  .agent_logs/  .agent_cache/  .worktrees/
```

只读资源（`src/prompts/scenes/*.md` 等）在包里，运行时通过
`src/core/runtime.py::resource_path()` 读取；首次运行会把场景模板
**播种**到 `.harness/prompts/`，用户之后可以直接改。

> 这条不是洁癖：onefile 每次启动的 `_MEIPASS` 都是新临时目录，
> 把 config.json 写进去 = 每次重启都丢。

## 4. 独立窗口不依赖浏览器

窗口实现见 `src/core/desktop.py`，三档：

| 档 | 依赖 | 何时用 |
|---|---|---|
| `webview` | pywebview + **WebView2 运行库**（Windows 系统组件） | 首选；默认 `auto` 优先它 |
| `app` | Edge / Chrome 的 `--app` 模式 | WebView2 不可用时兜底（仍算依赖浏览器） |
| `browser` | 默认浏览器 | 最后兜底，会打印警告 |

- 构建时带上 `pywebview` 才有第一档：`pip install -e ".[desktop]"`（构建脚本默认会装）。
- WebView2 运行库：Windows 11 自带；Windows 10 一般随 Edge 安装。缺失时
  `--version` 会显示 `app` 或 `browser`，`--ui` 也会明确提示，不会静默降级。
- 想强制某档：`Forgehand.exe --ui --window webview`，或在 `config.json` 里设
  `ui.window`。

## 5. 验收命令用哪个 Python

exe 里**不打包 pytest / ruff**：那会把几百 MB 塞进包里，而且跑的不是用户项目
的依赖，测出来的结果没有意义。所以 `sandbox.run_command` 在打包形态下会把
`python` 换成**本机真实解释器**，顺序是：

1. `config.runtime.python`（绝对路径，显式优先）
2. 项目里的 `.venv\Scripts\python.exe`
3. `PATH` 上的 `python` / `python3`
4. Windows `py` 启动器

一个都找不到时，验收会失败并给出上面四条可选做法 —— 不会让模型看到
"命令不存在: python" 然后反复改代码。

## 7. 本机验证记录（2026-11-14）

在同一台 Windows 机器上实际构建并跑过：

| 检查 | 结果 |
|---|---|
| `python -m PyInstaller packaging\forgehand.spec` | 构建成功，`dist\Forgehand` 约 26 MB（已排除 Qt） |
| `Forgehand.exe --version` | 运行形态 exe / 根目录=exe 目录 / 独立窗口=webview / 验收 Python=本机真实路径 |
| `Forgehand.exe --holes` | 退出码 0；重定向输出为 UTF-8 |
| 首次运行 | 在 exe 旁生成 `config.json`、`.harness\tasks.json`，并把三份场景模板播种到 `.harness\prompts` |
| `Forgehand.exe --ui --window webview` | 进程存活、`http://127.0.0.1:<port>/` 返回 200（页面 26 KB），由 WebView2 承载窗口 |
| 双击 / 无参数启动 | 直接进工作台；控制台窗口由 `runtime.hide_console_if_owned()` 隐藏，日志写 `.harness\app.log`；`C:\Temp\...` 纯英文路径实测 HTTP 200、页面含三视图 |
| 单文件版 · 中文路径 | `C:\Users\Lenovo\Desktop\中文测试2\Forgehand.exe` 双击式启动 → HTTP 200、页面含三视图与图标 |
| 单文件版 · D 盘 | `D:\ForgehandTest\Forgehand.exe` → HTTP 200；`D:\中文目录` 下 `--version` 正常 |
| 单文件版 · 中文父目录 | `C:\Users\Lenovo\Desktop\中文测试2`（目录名含中文）GUI 正常；解包目录是 `%TEMP%\_MEIxxxx`（ASCII） |
| 图标 | exe 图标 = 定稿包 06（7 档 ico）；页面 favicon / 标题栏 = 09（`/api/icon`） |
| 中文安装路径（目录版） | 本机测试环境（带文件沙箱）里 exe 写 `%LOCALAPPDATA%` 被拒，桥接未生效、降级 `app` 窗口；桥接机制本身已用同版本 `Python.Runtime.dll` 单独验证可加载。**单文件版没有这个问题** |

> 未验证：签名、安装包（MSI/Inno Setup）、Windows 10 老机器的 WebView2 缺失场景。
> 后者代码里有降级路径（webview → app → browser），但没有实机日志。

## 7.1 GUI 优先：双击不弹终端

- 打包用 **windowed 子系统**（`CONSOLE = False` / `--windowed`）：双击 exe
  完全没有控制台窗口，直接进工作台。
- 从 cmd / PowerShell 启动时，`runtime.attach_console()` 用 `AttachConsole`
  接住父控制台，再按父进程的 stdout 句柄恢复输出：
  - 句柄是控制台 → `CONOUT$`，`--status`、`--diagnose` 照常显示；
  - 句柄被重定向（`> out.txt` / 管道）→ `msvcrt.open_osfhandle` 重新包成
    文本流，重定向内容不丢。
- 双击（没有父控制台）时 `AttachConsole` 失败，输出写 `.harness\app.log`，
  崩溃信息仍可查。

## 7.2 安装路径：强烈建议纯英文

WebView2 由 pywebview + pythonnet 驱动，而 .NET Framework 的装载器在
**非 ASCII 路径**下解析程序集失败（实测报错：
`Failed to resolve Python.Runtime.Loader.Initialize`）。程序会这样兜：

1. 检测到 exe 路径含中文 / 非 ASCII 时，把 `pythonnet` 的 `runtime/`
   复制到 `%LOCALAPPDATA%\forgehand-clr\<hash>\pythonnet\runtime\`；
2. 把 `pythonnet.__file__` 指过去，让 `Assembly.LoadFrom` 拿到英文路径；
3. 复制或加载仍失败时，窗口降级到 Edge `--app`，并在日志里写明原因。

所以：**装到 `C:\Forgehand` 这类纯英文目录最稳**；中文目录下会自动尝试
桥接，桥接失败会有明确提示，不会静默变成浏览器窗口。

## 7.3 为什么不能放在项目目录里运行（重要）

项目目录（`C:\Users\Lenovo\Desktop\项目\锻匠工坊`）上有**沙箱 ACL**：
低完整性标签（`Mandatory Label\Low Mandatory Level`）+ 自定义拒绝项。
从那里启动的 exe 会继承低完整性，**没有权限把运行库解压到 `%TEMP%`**，
PyInstaller 直接报：

```
[PYI-5704:ERROR] Could not create temporary directory!
```

这不是中文路径的问题：同一个 exe 拷到桌面、`D:\`、`C:\Temp\` 都能跑；
只有“项目文件夹内部”不行。两种解法：

1. **双击 `dist\启动.cmd`**：它把 `Forgehand.exe` 复制到
   `%USERPROFILE%\Desktop\Forgehand\` 再启动（桌面副本是正常完整性），
   之后的配置与 .harness 都在那个文件夹里；
2. 手动把 exe 拷到桌面 / D 盘 / 其它普通目录，再双击。

`--diagnose` 同样要在**复制出去的那一份**上跑：

```powershell
cd $env:USERPROFILE\Desktop
.\Forgehand.exe --diagnose
```

## 8. 安装向导（单文件，发给用户就这一个 exe）

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_installer.ps1
# 产物：dist\Forgehand-Setup.exe（内含主程序）
```

用户双击后跟着向导走：欢迎 → 选安装目录 / 是否建快捷方式 / 是否装完启动 →
进度 → 完成。特点：

- **免管理员**：默认装到 `%LOCALAPPDATA%\Programs\Forgehand`，也可以选 D 盘；
- 安装目录里会放主程序、使用说明、`version.txt` 和 `uninstall.cmd`（不复制 60MB 安装包）；
- 写 HKCU 卸载项（设置 → 应用 → 锻匠 可卸载），创建桌面 / 开始菜单快捷方式；
- 静默安装（自动化用）：

```powershell
dist\Forgehand-Setup.exe --silent --dir D:\Forgehand --desktop --startmenu
dist\Forgehand-Setup.exe --uninstall --silent --dir D:\Forgehand
```

- 更新：重新跑新安装包即可，`config.json` / `.harness` 不会被删；
- 卸载：设置 → 应用 → 锻匠 → 卸载，或运行安装目录里的 `uninstall.cmd`；
  用户配置和任务会一并删除（先备份 `.harness`）。

## 9. 已知边界

- **不签名**：SmartScreen 会提示"未知发布者"，这是未签名 exe 的正常行为；
  正式分发要买代码签名证书，本仓库不处理。
- **杀毒误报**：PyInstaller onefile 自解压容易被误判；onedir 更稳。
- **体积**：onedir 约 25–40 MB（不含 pywebview/WebView2）。
- **跨平台**：PyInstaller 不能交叉编译；exe 只能在 Windows 上构建。
- **Python 版本**：构建机用 3.10+ 即可；用户机器上的验收 Python 版本由
  用户自己的环境决定。
