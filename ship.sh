#!/bin/zsh
set -euo pipefail
cd "$HOME/Projects/Poly"

echo "== Sync =="
git pull --rebase

if [[ -n "$(git status --porcelain)" ]]; then
  echo "STOP: uncommitted changes. Commit or stash first:"
  git status --short
  exit 1
fi

echo "== Tests =="
if [[ -d tests ]]; then
  ./venv/bin/python -m unittest discover -s tests -q
else
  echo "No tests/ directory yet — skipping (Claude review item #1)"
fi

echo "== Build + install =="
./build_mac_app.sh --install

echo "== Ship state =="
git log -1 --oneline
git status -sb
echo "Installed: /Applications/Polymarket Sports Finder.app"
echo "Relaunch the app from Dock/Applications to pick up this build."
