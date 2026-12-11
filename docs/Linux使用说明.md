# Linux 使用说明（源版）

当前 Linux 支持是 **源版可用 + 打包脚本**，还没有在 Linux 实机上完成完整验收；Windows 安装包/WebView2 不适用。

## 运行

```bash
sudo apt install python3 python3-venv python3-pip    # Debian/Ubuntu
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
./start.sh
```

启动后默认打开浏览器工作台。建议首次用：

```bash
python -m src.main --ui --window browser
```

Linux 没有 WebView2；`--window browser` 不依赖 Edge。装了 pywebview 且系统有 GTK/Qt 时，可以试 `--window webview`，但当前未做 Linux 实机验证。

## 构建（必须在 Linux 上）

PyInstaller 不能从 Windows 交叉编译 Linux 二进制：

```bash
chmod +x packaging/build_linux.sh
./packaging/build_linux.sh
```

产物：

```text
dist/Forgehand-Linux/Forgehand-Linux
```

这是 onedir，需要整个目录一起分发；`packaging/Forgehand.desktop` 只是桌面入口模板，安装路径需要按实际目录改 `Exec=`。

## 当前 Linux 限制

- 没有 Linux 安装器，只有源版和 PyInstaller onedir；
- 没有 WebView2；独立窗口依赖 pywebview + GTK/Qt，默认建议 browser；
- Key 降级文件是 `0o600 + base64`，不是 Windows DPAPI；
- 防休眠目前只实现 Windows `SetThreadExecutionState`，Linux 为 no-op；
- PowerShell 文件选择框不可用，路径需要手填或使用浏览器能力；
- 插件、沙箱、pytest/ruff 验收走现有 Python 路径。

## 验收

```bash
python -m pytest tests -q
ruff check src tests --select F401,F841,E722
```

Linux 实机还需要补：`xdg-open` 浏览器路径、pywebview 依赖、无桌面环境的 headless 启动、路径权限。
