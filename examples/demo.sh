#!/usr/bin/env bash
# Full end-to-end demo. Spawns planner + executor (auto-responders),
# launches a graph, and waits for completion.
set -euo pipefail

SESSION="${SESSION:-agentmux-demo}"
HERE="$(cd "$(dirname "$0")" && pwd)"

# Start broker if not up
if ! agentmux status 2>/dev/null | grep -q '"broker": "up"'; then
  echo "[demo] starting broker in background..."
  nohup agentmux daemon > /tmp/agentmux-daemon.log 2>&1 &
  sleep 1
fi

# Clean slate
agentmux kill "$SESSION" -y 2>/dev/null || true

# Spawn auto-responding agents
agentmux spawn planner  --session "$SESSION" --role planner \
  --adapter shell --run "bash $HERE/auto_responder.sh"
agentmux spawn executor --session "$SESSION" --role executor \
  --adapter shell --run "bash $HERE/auto_responder.sh"
agentmux spawn reviewer --session "$SESSION" --role reviewer \
  --adapter shell --run "bash $HERE/auto_responder.sh"
agentmux spawn researcher --session "$SESSION" --role researcher \
  --adapter shell --run "bash $HERE/auto_responder.sh"

sleep 2
agentmux agents

echo "[demo] launching graph..."
agentmux graph run "$HERE/graph.yaml" --wait --timeout 120

echo ""
echo "[demo] final state:"
agentmux graph list

echo ""
echo "[demo] attach to watch live: tmux attach -t $SESSION"
echo "[demo] dashboard: agentmux dashboard"
