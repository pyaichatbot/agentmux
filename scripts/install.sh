#!/usr/bin/env bash
# One-shot installer for agentmux.
set -euo pipefail

echo "[agentmux] checking prerequisites..."

if ! command -v python3 >/dev/null; then
  echo "error: python3 not found"
  exit 1
fi

if ! command -v tmux >/dev/null; then
  echo "warn: tmux not found. installing via your package manager is recommended:"
  echo "  apt install tmux     (Debian/Ubuntu)"
  echo "  dnf install tmux     (Fedora)"
  echo "  pacman -S tmux       (Arch)"
  echo "  brew install tmux    (macOS)"
fi

if ! python3 -c "import yaml" >/dev/null 2>&1; then
  echo "warn: PyYAML not installed. YAML graph specs will not work until you run:"
  echo "  python3 -m pip install -e '.[yaml]'"
fi

if ! command -v jq >/dev/null; then
  echo "warn: jq not found. examples/demo.sh and examples/auto_responder.sh expect jq."
fi

cd "$(dirname "$0")/.."
python3 -m pip install -e . "$@"

echo ""
echo "[agentmux] installing default config..."
agentmux install

echo ""
echo "[agentmux] done. try:"
echo "  agentmux status"
echo "  agentmux daemon -d    # start broker"
echo "  bash examples/demo.sh # run demo"
