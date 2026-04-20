#!/usr/bin/env bash
# Auto-responder agent. Acks every task, then returns a canned result.
# Useful for testing graphs without real LLMs.
set -euo pipefail

: "${AGENTMUX_AGENT:?set AGENTMUX_AGENT}"
INTERVAL="${AGENTMUX_POLL:-2}"
RESULT_TEXT="${RESULT_TEXT:-completed by $AGENTMUX_AGENT}"

echo "[auto:$AGENTMUX_AGENT] responder running"

while true; do
  msgs="$(agentmux inbox --json 2>/dev/null || echo '[]')"
  if [ "$msgs" != "[]" ]; then
    echo "$msgs" | jq -c '.[] | select(.kind=="task")' | while read -r m; do
      [ -z "$m" ] && continue
      id="$(echo "$m" | jq -r '.id')"
      sender="$(echo "$m" | jq -r '.from')"
      task_id="$(echo "$m" | jq -r '.task // empty')"
      graph_id="$(echo "$m" | jq -r '.graph // empty')"
      body="$(echo "$m" | jq -r '.body')"

      # Ack
      agentmux send --from "$AGENTMUX_AGENT" --to "$sender" \
        --kind ack --ref "$id" "ack" >/dev/null

      echo "[auto:$AGENTMUX_AGENT] working on: $body"
      sleep 1

      # Result
      args=(--from "$AGENTMUX_AGENT" --to "$sender" --kind result --ref "$id")
      [ -n "$task_id" ] && args+=(--task "$task_id")
      [ -n "$graph_id" ] && args+=(--graph "$graph_id")
      agentmux send "${args[@]}" "$RESULT_TEXT" >/dev/null
      echo "[auto:$AGENTMUX_AGENT] done: $id"
    done
  fi
  sleep "$INTERVAL"
done
