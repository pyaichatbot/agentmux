# Hooks

Shell scripts that run on broker events.

## Location

`~/.config/agentmux/hooks.d/`

Two layouts supported:

1. **Flat**: `hooks.d/on_task.sh` fires on task events.
2. **Subdir**: `hooks.d/on_task/*.sh` — all executables in the subdir fire.

Scripts must be executable (`chmod +x`).

## Events

| event            | fires when                                       |
|------------------|--------------------------------------------------|
| `on_register`    | Agent registered with broker.                    |
| `on_unregister`  | Agent removed.                                   |
| `on_task`        | Task message dispatched.                         |
| `on_ack`         | Ack message dispatched.                          |
| `on_result`      | Result message dispatched.                       |
| `on_error`       | Error message dispatched.                        |
| `on_note`        | Note message dispatched.                         |
| `on_timeout`     | Task not acked within `AGENTMUX_ACK_DEADLINE`.   |
| `on_graph_done`  | Graph finished (all tasks done/failed/skipped).  |

## Hook environment

Every hook receives:

### Stdin
Full JSON payload (varies by event).

### Env vars (message events)
- `AGENTMUX_EVENT` — the event name, e.g. `on_task`
- `AGENTMUX_MSG_ID`
- `AGENTMUX_MSG_KIND`
- `AGENTMUX_MSG_FROM`
- `AGENTMUX_MSG_TO`
- `AGENTMUX_MSG_BODY`
- `AGENTMUX_MSG_REF` (if set)
- `AGENTMUX_MSG_TASK` (if set)
- `AGENTMUX_MSG_GRAPH` (if set)
- `AGENTMUX_PAYLOAD` — the full JSON

### Env vars (graph events)
- `AGENTMUX_PAYLOAD` — JSON with `graph`, `status`

### Env vars (register/unregister)
- `AGENTMUX_PAYLOAD` — JSON with `agent`, `surface`, `role`

## Execution model

- Hooks run **asynchronously** in a background thread.
- Each hook has a **10-second timeout**. Longer-running hooks are killed.
- Hooks run in parallel if multiple match one event.
- Hook failures are logged, never block broker operation.

## Examples

### Desktop notification on timeout

```bash
# ~/.config/agentmux/hooks.d/on_timeout.sh
#!/usr/bin/env bash
notify-send -u critical "agentmux: task stalled" \
  "$AGENTMUX_MSG_FROM → $AGENTMUX_MSG_TO: $AGENTMUX_MSG_BODY"
```

### Slack webhook on graph completion

```bash
# ~/.config/agentmux/hooks.d/on_graph_done.sh
#!/usr/bin/env bash
status=$(echo "$AGENTMUX_PAYLOAD" | jq -r .status)
graph=$(echo "$AGENTMUX_PAYLOAD" | jq -r .graph)
curl -s -X POST "$SLACK_WEBHOOK_URL" \
  -H 'Content-Type: application/json' \
  -d "{\"text\": \"Graph $graph finished: $status\"}"
```

### Log everything to a file

```bash
# ~/.config/agentmux/hooks.d/on_task.sh
# ~/.config/agentmux/hooks.d/on_result.sh
# ~/.config/agentmux/hooks.d/on_error.sh
#!/usr/bin/env bash
echo "$(date -Is) $AGENTMUX_EVENT $AGENTMUX_MSG_FROM→$AGENTMUX_MSG_TO: $AGENTMUX_MSG_BODY" \
  >> ~/.agentmux-history.log
```

### Auto-forward errors to human

```bash
# ~/.config/agentmux/hooks.d/on_error.sh
#!/usr/bin/env bash
agentmux send --from agentmux-broker --to human --kind note \
  "error from $AGENTMUX_MSG_FROM: $AGENTMUX_MSG_BODY"
```

### Circuit breaker — kill runaway agent

```bash
# ~/.config/agentmux/hooks.d/on_task.sh
#!/usr/bin/env bash
# If one agent sends >20 tasks in 60s, unregister it.
count_file=/tmp/agentmux-rate-$AGENTMUX_MSG_FROM
now=$(date +%s)
echo "$now" >> "$count_file"
# Keep only last 60s
awk -v cutoff=$((now - 60)) '$1 >= cutoff' "$count_file" > "$count_file.tmp"
mv "$count_file.tmp" "$count_file"
count=$(wc -l < "$count_file")
if [ "$count" -gt 20 ]; then
  agentmux unregister "$AGENTMUX_MSG_FROM"
  notify-send "agentmux" "rate-limited $AGENTMUX_MSG_FROM"
fi
```

## Install defaults

```bash
agentmux install
```

This writes `.example` stubs into `hooks.d/`. Rename to activate:

```bash
cd ~/.config/agentmux/hooks.d
mv on_task.sh.example on_task.sh
chmod +x on_task.sh
```

## Debugging

Hooks are silent on failure. To debug:

```bash
# Make hook log to a known file
# ~/.config/agentmux/hooks.d/on_task.sh
#!/usr/bin/env bash
exec >> /tmp/my-hook.log 2>&1
set -x
echo "FIRED at $(date)"
echo "payload: $AGENTMUX_PAYLOAD"
```

Then tail `/tmp/my-hook.log`.
