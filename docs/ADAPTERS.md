# Adapters

Adapters tell agentmux how to launch a specific agent CLI inside a tmux pane.

## Built-in adapters

| name     | command       | purpose                       |
|----------|---------------|-------------------------------|
| `claude` | `claude`      | Anthropic Claude Code CLI.    |
| `codex`  | `codex`       | OpenAI Codex CLI.             |
| `aider`  | `aider`       | Aider pair programmer.        |
| `gemini` | `gemini`      | Google Gemini CLI.            |
| `cursor` | `cursor-agent`| Cursor CLI.                   |
| `shell`  | `bash`        | Plain bash (humans, scripts). |

List them:

```bash
agentmux adapters
```

## Using an adapter

```bash
agentmux spawn claude --adapter claude --role executor
agentmux spawn codex  --adapter codex  --role planner
```

Each spawn:

1. Creates a tmux window in the target session.
2. Injects env vars: `AGENTMUX_AGENT`, `AGENTMUX_ROLE`, `AGENTMUX_WORKSPACE_ID`, `AGENTMUX_SURFACE`, `AGENTMUX_SOCK`, plus any `adapter.env` values.
3. Registers the agent with the broker.
4. Launches the adapter's command in the pane.
5. Sends `pre_prompt` as a follow-up line when the adapter defines one.

## Overriding the launch command

```bash
agentmux spawn my-agent --adapter shell --run "python my_agent.py"
```

This skips the adapter's default command. Useful for custom agents or
running an adapter with non-default flags.

## Writing a new adapter

Create `agentmux/adapters/mycli.py`:

```python
from .base import Adapter, register

@register("mycli")
class MyCliAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__(
            name="mycli",
            command="mycli",
            args=["--no-banner", "--json"],
            description="My awesome agent CLI.",
            pre_prompt=(
                "You are running inside agentmux. "
                "Identity: $AGENTMUX_AGENT. Read AGENTS.md. "
                "Poll via `agentmux inbox --json`."
            ),
        )
```

Then import it in `adapters/__init__.py`:

```python
from . import claude, codex, aider, gemini, cursor, shell, mycli  # noqa
```

Your adapter is now available:

```bash
agentmux adapters
agentmux spawn foo --adapter mycli
```

## Adapter fields

| field         | purpose                                                        |
|---------------|----------------------------------------------------------------|
| `name`        | Adapter id used in `--adapter`.                                |
| `command`     | Binary to invoke.                                              |
| `args`        | Default args appended to the command.                          |
| `env`         | Extra env vars to set (merged with agentmux env).              |
| `description` | Shown in `agentmux adapters`.                                  |
| `pre_prompt`  | Text sent to the pane after launch for interactive LLM agents. |

## Non-interactive agents

For scripted agents (e.g. a cron-like worker), use the `shell` adapter and
point `--run` at your script:

```bash
agentmux spawn worker-1 --adapter shell \
  --role executor \
  --run "bash /path/to/my_worker.sh"
```

Your script reads env vars and polls `agentmux inbox --json` on a loop.
See `examples/auto_responder.sh` for a working template.

## Interactive LLM agents — best practice

Most LLM CLIs are interactive REPLs. They won't automatically read their
inbox. You have two options:

**Option A — tell the agent in the prompt:**

First message you send (as human or planner):

```
You are running inside agentmux. Your identity is codex. Every 10 seconds,
run `agentmux inbox --json` and process any pending messages. For each task,
send an ack, do the work, then send a result. Read AGENTS.md for the protocol.
```

**Option B — run a side-car poller that injects messages:**

Open a second pane beside the agent. The poller calls `agentmux inbox --json`
and pastes the body into the agent's pane via `tmux send-keys`. This is
brittle — Option A is usually better.

**Option C — wrap the CLI:**

Write a shell script that loops: (1) check inbox, (2) pipe body into the CLI
non-interactively, (3) capture output, (4) send result. This works well for
CLIs that support one-shot mode like `claude -p "..."`.
