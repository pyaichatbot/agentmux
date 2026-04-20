# Roles

Role-based permissions for agents. Prevents a planner from writing code or an
executor from replanning.

## Default roles

| role         | can send                                 | system prompt summary         |
|--------------|------------------------------------------|-------------------------------|
| `planner`    | task, ack, note, memory, ping            | Decomposes goals, assigns.    |
| `executor`   | ack, result, error, note, memory, ping   | Writes code, returns results. |
| `reviewer`   | ack, result, error, task, note, memory   | Tests, critiques, can reassign. |
| `researcher` | ack, result, error, note, memory, ping   | Gathers facts, cites sources. |
| `human`      | everything                               | You.                          |

## Config file

`~/.config/agentmux/roles.yaml` (created by `agentmux install`):

```yaml
planner:
  description: Decomposes goals into tasks.
  allowed_kinds: [task, ack, note, memory, ping]
  can_send_to: [executor, reviewer, researcher]
  system_prompt: |
    You are a PLANNER. Decompose the goal. Assign tasks.
    Never write code yourself.

executor:
  description: Writes and modifies code.
  allowed_kinds: [ack, result, error, note, memory, ping]
  system_prompt: |
    You are an EXECUTOR. Ack every task within 30s.
    Implement what the planner asks. Return results.

reviewer:
  description: Runs tests and reviews code.
  allowed_kinds: [ack, result, error, task, note, memory, ping]
  can_send_to: [executor]
  system_prompt: |
    You are a REVIEWER. Run tests. Critique diffs.
    Send fix tasks to the executor.

researcher:
  description: Gathers information.
  allowed_kinds: [ack, result, error, note, memory, ping]
  system_prompt: |
    You are a RESEARCHER. Gather facts. Cite sources.
```

Reloaded on every permission check — no restart needed.

## Enforcement

On every `send`, the broker looks up:

1. Sender's role (from `agents` table).
2. Recipient's role.
3. Message kind.

If the sender is not registered, the broker rejects the message before role
checks run.

Then checks:

- **Kind allowlist**: if `kind not in sender.allowed_kinds` → `PermissionError`.
- **Destination allowlist**: if `sender.can_send_to` is non-empty and `recipient.role not in sender.can_send_to` → `PermissionError`.

Empty `can_send_to` means "anyone". Empty `allowed_kinds` means "none" — agents
with no kinds allowed are effectively muted.

## Assigning roles

At spawn time:

```bash
agentmux spawn codex --adapter codex --role planner
```

Or when registering a pre-existing pane:

```bash
agentmux register my-agent --role executor --surface agentmux:2.0
```

## Viewing roles

```bash
agentmux roles        # list all defined roles + their permissions
agentmux agents       # see what each registered agent's role is
```

## Custom roles

Add any role name to `roles.yaml`:

```yaml
security-auditor:
  description: Static analysis + dependency scanning.
  allowed_kinds: [ack, result, error, note, memory]
  system_prompt: |
    You audit code for CVEs, secrets, and insecure patterns.
    Return findings as structured JSON.
```

Use it:

```bash
agentmux spawn audit-bot --role security-auditor --adapter shell \
  --run "bash run_audit_agent.sh"
```

## Role-based system prompts

The `system_prompt` field isn't enforced by the broker — it's a string you can
retrieve to inject into your agent:

```python
from agentmux.roles import system_prompt_for
prompt = system_prompt_for("executor")
```

Or from the shell:

```bash
# In your agent wrapper
agentmux roles | grep -A3 "^\* $AGENTMUX_ROLE:"
```

The auto_responder and other wrappers can prepend this to the first LLM call.

## Turning enforcement off

Delete `roles.yaml` and built-in defaults take over. Built-in defaults are
still permissive for known roles such as `human`, but senders must still be
registered with the broker.

To make it stricter, set every role's `can_send_to` explicitly.
