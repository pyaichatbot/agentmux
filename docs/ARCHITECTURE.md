# Architecture

How agentmux works under the hood.

## Overview

agentmux is three things glued together:

1. **tmux** as the terminal multiplexer (surfaces, panes, sessions).
2. **A Python broker daemon** listening on a Unix socket, backed by SQLite.
3. **A CLI** that both humans and agents use to talk to the broker.

Agents never talk to each other directly. Everything flows through the broker.

## Component diagram

```
         ┌──────────────────────────────────────────────────────┐
         │                tmux session (workspace)              │
         │                                                       │
         │   ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  │
         │   │ pane:       │  │ pane:       │  │ pane:       │  │
         │   │ claude      │  │ codex       │  │ reviewer    │  │
         │   │             │  │             │  │             │  │
         │   │ AGENTMUX_*  │  │ AGENTMUX_*  │  │ AGENTMUX_*  │  │
         │   │ env vars    │  │ env vars    │  │ env vars    │  │
         │   └──────┬──────┘  └──────┬──────┘  └──────┬──────┘  │
         │          │                │                │          │
         │          │  agentmux CLI  │  agentmux CLI  │          │
         └──────────┼────────────────┼────────────────┼──────────┘
                    │                │                │
                    ▼                ▼                ▼
                 ┌──────────────────────────────────────┐
                 │   /tmp/agentmux.sock (Unix socket)   │
                 │                                      │
                 │        agentmux broker daemon        │
                 │  ┌────────────────────────────────┐  │
                 │  │  Request handler (threaded)    │  │
                 │  │  - register / unregister       │  │
                 │  │  - send / inbox / history      │  │
                 │  │  - memory_{set,get,list,search}│  │
                 │  │  - graph_{launch,status,list}  │  │
                 │  └───────────────┬────────────────┘  │
                 │                  │                   │
                 │  ┌───────────────▼────────────────┐  │
                 │  │  Store (SQLite, WAL)           │  │
                 │  │  agents | messages | graphs    │  │
                 │  │  tasks  | memory               │  │
                 │  └────────────────────────────────┘  │
                 │                                      │
                 │  ┌────────────┐  ┌─────────────────┐ │
                 │  │ Timeout    │  │ Graph runner    │ │
                 │  │ watcher    │  │ (dispatches     │ │
                 │  │ thread     │  │  ready tasks)   │ │
                 │  └─────┬──────┘  └────────┬────────┘ │
                 │        │                  │          │
                 │        ▼                  ▼          │
                 │  ┌──────────────────────────────┐   │
                 │  │  Hook fireer (async)         │   │
                 │  │  ~/.config/agentmux/hooks.d/ │   │
                 │  └──────────────────────────────┘   │
                 └──────────────────────────────────────┘
```

## Message lifecycle

1. Agent runs `agentmux send --from planner --to executor --kind task "..."`.
2. CLI connects to Unix socket, serializes request as JSON line.
3. Broker validates kind, checks role permissions via `roles.py`.
4. Broker wraps it as a `Message`, assigns `msg_id`, sets `deadline` if task.
5. Broker persists to SQLite (`messages` table, `consumed=0`).
6. Broker nudges recipient's tmux pane: `# agentmux: task <id> from planner`.
7. Broker fires async hook: `on_task` script gets JSON on stdin.
8. Recipient polls: `agentmux inbox --json` → broker marks `consumed=1`.
9. Recipient processes, replies: `agentmux send --kind ack --ref <id>`.
10. Broker marks original message `acked=1` → watcher stops tracking it.
11. On `result`/`error` → marks `completed=1`. For graph tasks, broker can
    recover `task` / `graph` metadata from the referenced message and then
    promote dependents.

## Why Unix socket (not TCP, not a queue broker)

- **No network stack.** No ports. No auth layer needed.
- **File permissions** already restrict access (mode 0o600).
- **Local-only** is a feature — this is a single-developer tool.
- **Zero deps** besides Python stdlib.

## Trust boundary

- The broker trusts the local machine and the owner of the socket path.
- Sender identity is enforced against broker registration, not operating-system user ids.
- This is appropriate for a trusted single-user workstation or a tightly controlled WSL environment.
- It is not a hardened multi-user server design.

## Why SQLite (not JSON files, not Redis)

- Atomic transactions — inbox pop is guaranteed single-delivery.
- WAL mode — concurrent reads while writing.
- Full-text-like `LIKE` search for memory is good enough for humans.
- Survives broker restart. JSON files do not, cleanly.
- One file, zero ops.

## Why tmux (not screen, not zellij, not a new emulator)

- Already on every Linux box.
- `send-keys` and `capture-pane` are reliable and scriptable.
- Users keep their existing tmux config and muscle memory.
- Works identically under WSL2.

## Threading model

Broker process runs three concurrent roles:

- **Main thread**: serves socket via `ThreadingMixIn` — each request on its own thread.
- **Watcher thread**: loops every 5s, scans for unacked tasks past their ack deadline, synthesizes error messages back to senders, fires `on_timeout`.
- **Graph runner thread**: loops every 3s, for each `running` graph finds `ready_tasks` (pending + all deps done) and dispatches them.

All three share `Store` via thread-local connections. Writes take a lock.

## Extension points

- **New agent CLI** → add an `Adapter` in `adapters/<name>.py`, register with `@register("<name>")`.
- **New message kind** → add to `config.VALID_KINDS`, wire up in `broker._dispatch`.
- **New event** → call `hooks.fire("on_x", payload)` from anywhere.
- **Alternate transport** → swap Unix socket for TCP in `broker.serve()`.
