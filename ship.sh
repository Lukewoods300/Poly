#!/bin/zsh
set -euo pipefail
cd "${0:A:h}"

echo "== Sync =="
if [[ -n "$(git status --porcelain)" ]]; then
  echo "STOP: uncommitted changes. Commit or stash first:"
  git status --short
  exit 1
fi
git pull --rebase

echo "== Tests =="
./venv/bin/python -m unittest discover -s tests -q

echo "== Build + install =="
./build_mac_app.sh --install

echo "== Ship state =="
git log -1 --oneline
git status -sb
echo "Installed: /Applications/Polymarket Sports Finder.app"
echo "Relaunch the app from Dock/Applications to pick up this build."
