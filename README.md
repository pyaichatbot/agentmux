# agentmux

**Linux-native multi-agent orchestration on tmux + Unix sockets.**

Maintained by **Praveen Yellamaraju** ([`pyaichatbot`](https://github.com/pyaichatbot)).

Coordinate Claude Code, Codex, Aider, Gemini, Cursor (or any CLI agent) from
one terminal. No Electron. No new terminal emulator. Just tmux.

Runs on Linux and on Windows via WSL2.

---

## Features

- **Surfaces = tmux panes.** Workspaces = tmux sessions.
- **Durable broker** on a Unix socket. SQLite-backed (WAL mode).
- **XML message protocol** with refs, task ids, deadlines, idempotency.
- **DAG task graphs** from YAML/JSON. Auto-dispatch on dependency completion.
- **Role enforcement** (planner / executor / reviewer / researcher / human).
- **Shell hooks** in `~/.config/agentmux/hooks.d/` for event scripting.
- **Timeout watcher** — unacked tasks fire `on_timeout` and synthesize errors.
- **Shared memory** store with key/value + full-text-like search.
- **Curses TUI dashboard** — live view of agents, messages, graphs.
- **Adapters** for Claude, Codex, Aider, Gemini, Cursor, shell.

---

## Install

```bash
git clone https://github.com/pyaichatbot/agentmux.git
cd agentmux
bash scripts/install.sh
```

Or manually:

```bash
pip install -e .
agentmux install   # writes ~/.config/agentmux/{hooks.d, roles.yaml, examples}
```

Requirements: Python 3.10+, tmux 3.0+.

Recommended extras:
- `pip install -e ".[dev,yaml]"` for contributors
- `jq` for the demo and polling shell scripts
- `graphviz` to render DOT graphs

---

## Quickstart

**Terminal 1 — start broker:**
```bash
agentmux daemon -d            # detached; logs at /tmp/agentmux/broker.log
agentmux status               # verify it's up
```

**Terminal 2 — spawn agents + run a demo:**
```bash
bash examples/demo.sh         # creates 4 auto-responder agents + runs a graph
tmux attach -t agentmux-demo  # watch the action
```

**Or do it manually:**
```bash
agentmux spawn claude --adapter claude --role executor
agentmux spawn codex  --adapter codex  --role planner
agentmux agents

# Send your first task (as a human)
agentmux register human --role human
agentmux send --from human --to codex --kind task \
  "Plan how to add /health to the Flask app."
```

**Watch live:**
```bash
agentmux dashboard            # curses TUI
```

**Contributor smoke test:**
```bash
agentmux daemon -d
agentmux register human --role human --surface local:test
agentmux register exec --role executor --surface local:test
agentmux send --from human --to exec --kind task "ping"
agentmux inbox --agent exec --json
agentmux stop
```

---

## Task graphs (DAG)

Define a multi-agent workflow declaratively:

```yaml
# examples/graph.yaml
name: add-health-endpoint
tasks:
  - {name: plan,     agent: planner,  prompt: "Design /health.",       deps: []}
  - {name: research, agent: researcher, prompt: "Find conventions.",   deps: []}
  - {name: build,    agent: executor, prompt: "Implement it.",         deps: [plan, research]}
  - {name: test,     agent: reviewer, prompt: "Run tests.",            deps: [build]}
```

```bash
agentmux graph run examples/graph.yaml --wait
agentmux graph status <graph-id>
agentmux graph render <graph-id> --format dot | dot -Tpng > graph.png
```

The broker dispatches each task to the right agent when its deps are done.
Results flow back via `agentmux send --kind result --ref <message-id>`.

---

## Architecture

```
  tmux session (workspace)         agentmux broker daemon
  ┌─────────────────────────┐     ┌──────────────────────────┐
  │ ┌────────┐ ┌──────────┐ │     │  /tmp/agentmux.sock      │
  │ │ claude │ │  codex   │ │◄───►│                          │
  │ │ pane   │ │  pane    │ │     │  SQLite (WAL)            │
  │ │        │ │          │ │     │  ├── agents              │
  │ │        │ │          │ │     │  ├── messages            │
  │ └────────┘ └──────────┘ │     │  ├── graphs + tasks      │
  │     ...more panes...    │     │  └── memory              │
  └─────────────────────────┘     │                          │
                                   │  timeout watcher         │
                                   │  graph runner            │
                                   │  hook fireer             │
                                   └──────────┬───────────────┘
                                              │
                                              ▼
                                   ~/.config/agentmux/hooks.d/
                                     on_task.sh
                                     on_timeout.sh
                                     on_error.sh
```

---

## Protocol

Every message is an XML element. Example:

```xml
<agentmux id="a1b2c3" kind="task" from="planner" to="executor"
          ts="1234567890.123" deadline="1234568190.123"
          graph="g42" task="t7">
  <body>Implement the /health endpoint.</body>
  <meta>
    <item key="priority">high</item>
  </meta>
</agentmux>
```

Kinds: `task`, `ack`, `result`, `error`, `note`, `memory`, `ping`.

Rules (see `AGENTS.md` generated in your project):

1. Register each sender before it starts sending messages.
2. Ack every task within 30s (default). Broker fires `on_timeout` otherwise.
3. Every `ack` / `result` / `error` must include `--ref <message-id>`.
   For graph tasks, broker recovers `task` / `graph` metadata from that ref.
4. Never reply twice to the same `ref`.
5. If blocked, send `error` — never silence.
6. Stay in your role.

---

## Roles

Default roles in `~/.config/agentmux/roles.yaml`:

| Role       | Can send                              | Purpose                   |
|------------|---------------------------------------|---------------------------|
| planner    | task, ack, note, memory               | Decomposes goals.         |
| executor   | ack, result, error, note, memory      | Writes code.              |
| reviewer   | ack, result, error, task, note        | Tests + critiques.        |
| researcher | ack, result, error, note, memory      | Gathers info.             |
| human      | *all*                                 | You.                      |

Edit `roles.yaml` to restrict who can talk to whom.

---

## Hooks

Drop executable scripts into `~/.config/agentmux/hooks.d/`:

- `on_register` / `on_unregister`
- `on_task` / `on_ack` / `on_result` / `on_error` / `on_note`
- `on_timeout`
- `on_graph_done`

Every hook gets:
- Full JSON payload on **stdin**
- Flat env vars: `$AGENTMUX_EVENT`, `$AGENTMUX_MSG_ID`, `$AGENTMUX_MSG_FROM`,
  `$AGENTMUX_MSG_TO`, `$AGENTMUX_MSG_BODY`, `$AGENTMUX_MSG_KIND`, ...

Example — desktop notification on timeout:

```bash
# ~/.config/agentmux/hooks.d/on_timeout.sh
#!/usr/bin/env bash
notify-send "agentmux" "task $AGENTMUX_MSG_ID stalled"
```

---

## Shared memory

```bash
agentmux memory set shared api_base "http://localhost:8080"
agentmux memory get shared api_base --raw
agentmux memory search "api"
agentmux memory list --scope shared
```

Agents use this to share findings without cluttering chat.

---

## Windows

Use **WSL2**. Install tmux inside WSL. Everything works identically.

Git Bash has no tmux — not supported.

---

## CLI reference

```text
agentmux daemon [-d]          # run broker (foreground / detached)
agentmux stop                 # stop broker
agentmux status               # context + broker health
agentmux install              # install default configs

agentmux init [--path AGENTS.md]   # generate protocol doc in project
agentmux roles                     # list roles
agentmux adapters                  # list agent CLI adapters

agentmux spawn NAME --adapter claude --role executor --session agentmux
agentmux register NAME --role planner --surface session:win.pane
agentmux unregister NAME
agentmux agents [--json]
agentmux kill SESSION [-y]
agentmux attach [--session NAME]

agentmux send --from A --to B --kind task|ack|result|error|note [--ref ID] BODY
agentmux inbox [--agent X] [--peek] [--json]
agentmux history [--agent X] [--limit N] [--json]
agentmux capture SURFACE [--lines N]

agentmux graph run SPEC [--wait] [--timeout 1800]
agentmux graph status GRAPH_ID [--json]
agentmux graph list [--json]
agentmux graph render GRAPH_ID [--format dot|ascii]

agentmux memory set SCOPE KEY VALUE
agentmux memory get SCOPE KEY [--raw]
agentmux memory list [--scope X] [--json]
agentmux memory search QUERY [--scope X]

agentmux dashboard            # live TUI
```

---

## Development

```bash
pip install -e ".[dev,yaml]"
pytest -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the maintainer workflow and
[docs/SECURITY.md](docs/SECURITY.md) for deployment boundaries.

---

## License

MIT.
