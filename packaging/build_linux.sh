#!/usr/bin/env bash
# Linux 构建脚本：必须在 Linux 上运行（PyInstaller 不能交叉编译）。
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$root"
python3 -m pip install -e ".[exe]"
python3 -m PyInstaller --noconfirm --clean --onedir --windowed \
  --name Forgehand-Linux \
  --paths "$root" \
  --add-data "src/prompts:src/prompts" \
  --add-data "src/ui/assets:src/ui/assets" \
  --add-data "src/ui/vendor:src/ui/vendor" \
  --add-data "src/ui/samples:src/ui/samples" \
  --add-data "src/ui/plugins:src/ui/plugins" \
  --add-data "config.example.json:." \
  --add-data "plugins_market.json:." \
  --add-data "plugins_market.sig:." \
  --add-data "plugins_market/packages:plugins_market/packages" \
  packaging/forgehand_entry.py
echo "构建完成: dist/Forgehand-Linux/Forgehand-Linux"
