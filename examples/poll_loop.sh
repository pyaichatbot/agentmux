#!/usr/bin/env bash
# Polling loop for a shell-based agent surface.
# Requires: agentmux on PATH, jq (optional but recommended).
set -euo pipefail

: "${AGENTMUX_AGENT:?set AGENTMUX_AGENT}"
INTERVAL="${AGENTMUX_POLL:-5}"

echo "[agent:$AGENTMUX_AGENT] polling every ${INTERVAL}s. Press Ctrl-C to stop."

while true; do
  msgs="$(agentmux inbox --json 2>/dev/null || echo '[]')"
  if [ "$msgs" != "[]" ]; then
    count="$(echo "$msgs" | jq 'length' 2>/dev/null || echo 0)"
    echo ""
    echo "=== [$AGENTMUX_AGENT] $count message(s) at $(date +%H:%M:%S) ==="
    echo "$msgs" | jq -r '.[] | "- [\(.kind)] from \(.from) id=\(.id): \(.body)"' 2>/dev/null \
      || echo "$msgs"
    # Auto-ack tasks
    echo "$msgs" | jq -c '.[] | select(.kind=="task")' 2>/dev/null | while read -r m; do
      [ -z "$m" ] && continue
      id="$(echo "$m" | jq -r '.id')"
      sender="$(echo "$m" | jq -r '.from')"
      agentmux send --from "$AGENTMUX_AGENT" --to "$sender" \
        --kind ack --ref "$id" "received" >/dev/null || true
    done
  fi
  sleep "$INTERVAL"
done
