"""Text templates: AGENTS.md, example graph specs, hooks, etc."""

AGENTS_MD = """# AGENTS.md — agentmux inter-agent protocol

This project uses **agentmux** for agent-to-agent coordination.

## Your identity (env vars inside your tmux surface)

- `AGENTMUX_AGENT` — your agent name (e.g. `claude`, `codex`)
- `AGENTMUX_ROLE` — your role (planner/executor/reviewer/researcher)
- `AGENTMUX_WORKSPACE_ID` — tmux session name
- `AGENTMUX_SURFACE` — your tmux target, e.g. `agentmux:1.0`
- `AGENTMUX_SOCK` — broker socket path

## Core commands

```bash
agentmux status                       # where am I?
agentmux agents                       # list peers + roles
agentmux register "$AGENTMUX_AGENT" --role "$AGENTMUX_ROLE"   # required before sending
agentmux send --from "$AGENTMUX_AGENT" --to <peer> --kind task "goal"
echo "body" | agentmux send --from "$AGENTMUX_AGENT" --to <peer> --kind task -
agentmux inbox --json                 # pop pending messages (consumes)
agentmux inbox --peek --json          # peek without consuming
agentmux send --from "$AGENTMUX_AGENT" --to <peer> --kind ack    --ref <id> "ok"
agentmux send --from "$AGENTMUX_AGENT" --to <peer> --kind result --ref <id> "output"
agentmux send --from "$AGENTMUX_AGENT" --to <peer> --kind error  --ref <id> "reason"

agentmux memory set shared key "value"       # shared memory
agentmux memory get shared key
agentmux memory search "query"
```

## Message kinds

| kind   | meaning                                  |
|--------|------------------------------------------|
| task   | request peer to do something             |
| ack    | confirm receipt within 30s (required)    |
| result | return output for a referenced task      |
| error  | failure for a referenced task            |
| note   | informational, no reply expected         |
| memory | broadcast a fact into shared memory      |
| ping   | liveness check                           |

## Hard rules (read twice)

1. **Ack every task within 30s.** Broker times out and emits `on_timeout`.
2. **Register before sending.** Self-declared sender names are rejected.
3. **Every ack/result/error must include `--ref <message_id>`.**
4. **Never reply twice to the same ref.** Check before replying.
5. **If blocked, send `error` — never silence.**
6. **Stay in your role.** Planners don't write code. Executors don't plan.
7. **Shared memory beats chat.** Put reusable facts in `agentmux memory set shared`.

## Polling loop (recommended every 5-10s)

```bash
while true; do
  msgs=$(agentmux inbox --json)
  [ "$msgs" != "[]" ] && handle "$msgs"
  sleep 5
done
```

## Roles

See `~/.config/agentmux/roles.yaml` for role definitions and permissions.
Default roles: `planner`, `executor`, `reviewer`, `researcher`, `human`.

## Logs

- Messages: `/tmp/agentmux/agentmux.db` (SQLite)
- Hook log: `/tmp/agentmux/hooks.log`
- View recent: `agentmux history --limit 50`
"""


EXAMPLE_GRAPH_YAML = """# Example task graph. Launch with: agentmux graph run examples/graph.yaml
name: hello-world-feature
tasks:
  - name: plan
    agent: planner
    prompt: "Design an approach for adding a /health endpoint to the Flask app."
    deps: []

  - name: implement
    agent: executor
    prompt: "Implement the /health endpoint per the planner's design."
    deps: [plan]

  - name: test
    agent: reviewer
    prompt: "Write and run tests for /health. Return pass/fail with details."
    deps: [implement]
"""


EXAMPLE_GRAPH_JSON = """{
  "name": "hello-world-feature",
  "tasks": [
    {"name": "plan", "agent": "planner", "prompt": "Design /health endpoint.", "deps": []},
    {"name": "implement", "agent": "executor", "prompt": "Implement /health.", "deps": ["plan"]},
    {"name": "test", "agent": "reviewer", "prompt": "Test /health.", "deps": ["implement"]}
  ]
}
"""
