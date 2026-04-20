# Protocol

The agentmux message protocol. Version 1.

## Wire format

Messages are XML elements with a single root `<agentmux>`. Fields:

### Attributes (required)

| attr   | type   | description                                |
|--------|--------|--------------------------------------------|
| `id`   | string | Unique message id (12-char hex).           |
| `kind` | string | One of: task, ack, result, error, note, memory, ping. |
| `from` | string | Sender agent name.                         |
| `to`   | string | Recipient agent name.                      |
| `ts`   | float  | Unix timestamp (creation).                 |

### Attributes (optional)

| attr       | type   | description                                    |
|------------|--------|------------------------------------------------|
| `ref`      | string | Id of the message this one replies to.         |
| `task`     | string | Task node id (for DAG tasks).                  |
| `graph`    | string | Graph id (for DAG tasks).                      |
| `deadline` | float  | Unix timestamp; if no ack by then → timeout.   |

### Children

- `<body>` — the main content (string).
- `<meta>` — optional: repeated `<item key="...">value</item>`.

### Example

```xml
<agentmux id="a1b2c3d4e5f6"
          kind="task"
          from="planner"
          to="executor"
          ts="1713571200.123"
          deadline="1713571500.123"
          graph="g42ab"
          task="t7xy">
  <body>Implement the GET /health endpoint.</body>
  <meta>
    <item key="priority">high</item>
    <item key="due">2026-04-22</item>
  </meta>
</agentmux>
```

## Screen-buffer framing

When a message is embedded in terminal output, it is wrapped:

```
<<<AGENTMUX
<agentmux ...>...</agentmux>
AGENTMUX>>>
```

Parsers scan for `<<<AGENTMUX` ... `AGENTMUX>>>` blocks and extract the XML.

This is only relevant if you're screen-scraping. The normal path is
`agentmux inbox --json`, which returns JSON, not XML.

## Message kinds

### `task`
A request for another agent to do work. Sender MUST already be registered with the broker. MUST be acked within `AGENTMUX_ACK_DEADLINE` (default 30s). MUST produce a `result` or `error` within the deadline.

### `ack`
"I got it, I'm working on it." MUST include `ref`. Cheap and fast — send immediately on receipt. `ref` points to the original message id.

### `result`
"Here is the output of the task you sent." MUST include `ref`. Terminates the task. For graph tasks, the broker resolves `task` / `graph` metadata from the referenced message when omitted.

### `error`
"I cannot complete the task." MUST include `ref`. Terminates the task with failure. For graph tasks, the broker resolves `task` / `graph` metadata from the referenced message when omitted.

### `note`
Informational, no reply expected. Use for progress updates or broadcasts. Does not require `ref`.

### `memory`
Broadcast a fact into shared memory. Prefer `agentmux memory set` CLI. Kept as a message kind so memory writes appear in history.

### `ping`
Liveness check. Responder sends a `note` back with body "pong". Optional.

## State machine for a task

```
             sender sends task
                    │
                    ▼
               ┌─────────┐
               │ pending │ (in recipient's inbox, not popped)
               └────┬────┘
                    │ recipient calls inbox
                    ▼
               ┌──────────┐
               │ consumed │ (recipient has it in-hand)
               └────┬─────┘
         ┌──────────┼───────────┐
         │          │           │
   recipient   recipient    no ack before
   sends ack   sends        deadline
               error/result       │
         │          │             ▼
         ▼          ▼        ┌──────────┐
    ┌────────┐  ┌──────────┐│ timeout  │
    │ acked  │  │completed ││(synthetic│
    └───┬────┘  └──────────┘│ error)   │
        │                   └──────────┘
        │  still awaiting result
        │     within task deadline
        ▼
   ┌──────────┐       ┌──────────┐
   │completed │       │ timeout  │
   │  (ok)    │       │          │
   └──────────┘       └──────────┘
```

## Idempotency

- Messages with identical `id` are deduplicated by `INSERT OR REPLACE`.
- Replying twice to the same `ref` is a protocol violation — responders MUST check before replying.
- `ack` is safe to retry; receiving multiple acks has no effect beyond the first.

## Rate limits & sanity

- There are no enforced rate limits. A runaway agent can flood the broker.
- Roles (see `roles.py`) are the first line of defense.
- Consider adding a cooldown hook on `on_task` for production use.

## Versioning

This is protocol v1. Breaking changes will add an `xmlns` or `version` attribute
to the root element.
