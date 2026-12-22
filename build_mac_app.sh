#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PYTHON="${PYTHON:-./venv/bin/python}"
APP_NAME="Polymarket Sports Finder"

"$PYTHON" scripts/make_icon.py

"$PYTHON" -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --onedir \
  --name "$APP_NAME" \
  --icon "assets/AppIcon.icns" \
  --add-data "templates:templates" \
  --add-data "static:static" \
  --osx-bundle-identifier "com.polymarket.sportsfinder" \
  desktop.py

# Keep the project folder tidy by removing PyInstaller's intermediate build/ and .spec
rm -rf build "${APP_NAME}.spec"

echo ""
echo "Built: dist/${APP_NAME}.app"

if [[ "${1:-}" == "--install" ]]; then
  rm -rf "/Applications/${APP_NAME}.app"
  cp -R "dist/${APP_NAME}.app" "/Applications/${APP_NAME}.app"
  echo "Installed: /Applications/${APP_NAME}.app"
fi
