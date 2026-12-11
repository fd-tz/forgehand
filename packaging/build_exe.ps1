# 把锻匠 / Forgehand 打成 Windows exe
#
# 用法（在项目根目录）：
#   powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
#   powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1 -Folder
#
# 默认产物：dist\Forgehand.exe
#   —— **单文件**，放哪都行（中文路径 / D 盘 / U 盘），双击直接进工作台。
#      PyInstaller 会把它解到 %TEMP% 下的 ASCII 目录再启动，
#      所以安装路径是中文也不影响 WebView2 加载（实测）。
# -Folder：dist\Forgehand\Forgehand.exe（onedir，启动略快，但必须整目录一起拷）
param(
    [switch]$Folder,
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "==> 项目根: $root" -ForegroundColor Cyan
Write-Host "==> Python: $(python -V 2>&1)"

if (-not $SkipInstall) {
    Write-Host "==> 安装打包依赖（pyinstaller + pywebview）" -ForegroundColor Cyan
    python -m pip install -e ".[exe,desktop]"
}

$icon = Join-Path $root "packaging\forgehand.ico"
$iconArg = @()
if (Test-Path $icon) { $iconArg = @("--icon", $icon) }

if (-not $Folder) {
    Write-Host "==> 构建单文件版（推荐：中文路径 / D 盘都能直接跑）" -ForegroundColor Cyan
    python -m PyInstaller --noconfirm --clean --onefile --windowed `
        --name Forgehand `
        --paths $root `
        --add-data "src/prompts;src/prompts" `
        --add-data "src/ui/assets;src/ui/assets" `
        --add-data "src/ui/vendor;src/ui/vendor" `
        --add-data "src/ui/samples;src/ui/samples" `
        --add-data "src/ui/plugins;src/ui/plugins" `
        --add-data "config.example.json;." `
        --add-data "packaging\forgehand.ico;packaging" `
        --add-data "plugins_market.json;." `
        --add-data "plugins_market.sig;." `
        --add-data "plugins_market/packages;plugins_market/packages" `
        --splash "packaging\splash.png" `
        @iconArg `
        "packaging/forgehand_entry.py"
    $dist = Join-Path $root "dist\Forgehand.exe"
    if (-not (Test-Path $dist)) { throw "构建失败：找不到 $dist" }
    $readme = Join-Path $root "dist\使用说明.txt"
    Copy-Item (Join-Path $root "packaging\使用说明.txt") $readme -Force
} else {
    Write-Host "==> 构建目录版（必须整个文件夹一起拷）" -ForegroundColor Cyan
    python -m PyInstaller --noconfirm --clean `
        @iconArg `
        "packaging\forgehand.spec"
    $dist = Join-Path $root "dist\Forgehand\Forgehand.exe"
    if (-not (Test-Path $dist)) { throw "构建失败：找不到 $dist" }
    Copy-Item (Join-Path $root "config.example.json") (Join-Path $root "dist\Forgehand") -Force
}

Write-Host ""
Write-Host "构建完成: $dist" -ForegroundColor Green
Write-Host "  1) 双击即进工作台（控制台窗口自动隐藏）"
Write-Host "  2) 首次运行生成 config.json / .harness（就在 exe 旁边）"
Write-Host "  3) 打不开：Forgehand.exe --diagnose 生成诊断报告"
Write-Host ""
Write-Host "注意：验收命令用你项目自己的 Python/pytest/ruff；"
Write-Host "      找不到时会在 .venv 或 config.runtime.python 里找。"
