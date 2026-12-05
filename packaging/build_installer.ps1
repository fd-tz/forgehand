# 生成单文件安装向导：dist\Forgehand-Setup.exe
#
# 前置：先有 dist\Forgehand.exe（build_exe.ps1 的产物）。
# 用法：powershell -ExecutionPolicy Bypass -File packaging\build_installer.ps1
param([switch]$SkipAppBuild)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$app = Join-Path $root "dist\Forgehand.exe"
if (-not (Test-Path $app)) {
    if ($SkipAppBuild) { throw "缺少 dist\Forgehand.exe，先跑 build_exe.ps1" }
    Write-Host "==> 先构建主程序" -ForegroundColor Cyan
    & powershell -ExecutionPolicy Bypass -File (Join-Path $root "packaging\build_exe.ps1")
    if (-not (Test-Path $app)) { throw "主程序构建失败" }
}

$readme = Join-Path $root "dist\README.txt"
if (-not (Test-Path $readme)) { Copy-Item (Join-Path $root "dist\使用说明.txt") $readme -Force }

Write-Host "==> 构建安装向导（单文件，内含主程序）" -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name Forgehand-Setup `
    --paths $root `
    --icon "packaging\forgehand.ico" `
    --add-data "dist\Forgehand.exe;payload" `
    --add-data "dist\README.txt;payload" `
    --add-data "packaging\forgehand.ico;icon" `
    "packaging\installer.py"

$out = Join-Path $root "dist\Forgehand-Setup.exe"
if (-not (Test-Path $out)) { throw "安装包构建失败：找不到 $out" }
$size = [math]::Round((Get-Item $out).Length / 1MB, 1)
Write-Host ""
Write-Host "安装包完成: $out ($size MB)" -ForegroundColor Green
Write-Host "  双击 → 跟着向导安装（免管理员）"
Write-Host "  静默: Forgehand-Setup.exe --silent --dir D:\Forgehand"
Write-Host "  卸载: 设置 → 应用 → 锻匠，或安装目录里的 Uninstall.exe"
