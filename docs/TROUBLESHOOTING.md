# Troubleshooting

## Broker won't start

**Symptom**: `agentmux daemon` exits with "broker already running" or fails on an old socket file.

**Cause**:
- a live broker is already bound to that socket path, or
- a stale socket file remains from a crashed previous broker.

**Fix**:
```bash
agentmux status
rm -f /tmp/agentmux.sock /tmp/agentmux/broker.pid
agentmux daemon -d
```

Only remove the socket after confirming no live broker is using it.

## "broker not running"

**Symptom**: Every CLI command prints "broker not running".

**Fix**:
```bash
agentmux status            # confirms broker is down
agentmux daemon -d         # start it in the background
tail -f /tmp/agentmux/broker.log   # watch for errors
```

## tmux not found

**Symptom**: `tmux required. install it first.`

**Fix** (Linux):
```bash
apt install tmux           # Debian/Ubuntu
dnf install tmux           # Fedora
pacman -S tmux             # Arch
```

**Fix** (WSL): install inside your WSL2 distro, not Windows.

## Agent not receiving messages

**Symptom**: `agentmux send` succeeds but the agent never replies.

**Checklist**:

1. Is the agent registered? `agentmux agents` should list it.
2. Is it polling? `agentmux inbox --peek --agent <name>` — are messages there?
3. Check `/tmp/agentmux/broker.log` for dispatch errors.
4. The tmux pane nudge (`# agentmux: ...`) only notifies — interactive LLMs
   won't auto-poll. See `docs/ADAPTERS.md` — "Interactive LLM agents".

## Messages stuck in "consumed but no reply"

**Symptom**: Tasks are popped but never acked or completed.

**Cause**: The agent's polling script crashed, or the agent is an interactive
LLM that popped the message but didn't know what to do with it.

**Debug**:
```bash
agentmux history --agent <name> --limit 20
agentmux capture <surface> --lines 200    # see what's in the pane
```

## Role permission errors

**Symptom**: `send` fails with `role 'X' cannot send kind='Y'`.

**Cause**: `~/.config/agentmux/roles.yaml` restricts what this role can do.

**Fix**: Edit the roles file, or spawn the agent with a different role:
```bash
agentmux unregister myagent
agentmux spawn myagent --role human --adapter shell
```

## Timeouts firing on working tasks

**Symptom**: `on_timeout` hook fires even though the agent did reply.

**Cause**: Ack came later than `AGENTMUX_ACK_DEADLINE` (default 30s). For
slow agents, raise it:

```bash
export AGENTMUX_ACK_DEADLINE=120
agentmux daemon -d
```

## Graph stuck at "running" forever

**Symptom**: `agentmux graph status <id>` shows pending tasks that never start.

**Checklist**:

1. Are the deps actually `done`? Check: `agentmux graph render <id>`.
2. Did an upstream task `fail`? Downstream deps won't auto-fail. See
   `docs/GRAPHS.md` → "Failure semantics".
3. Is the broker's graph runner alive? It's a thread; if the broker crashed
   and was restarted, in-flight messages are preserved but the graph
   runner picks up on the next poll (3s).

## Dashboard shows "broker: DOWN" but commands work

**Cause**: Usually a timing issue — dashboard's 1s ping timeout. Press `r`
to refresh, or `q` and relaunch.

## SQLite "database is locked"

**Symptom**: Rare error under heavy concurrent load.

**Fix**: The store already uses WAL mode and a global write lock. If you're
hitting this, you're likely running two broker processes. Check:

```bash
pgrep -af 'agentmux daemon'
```

Kill all but one. Only one broker per socket path.

## Memory store grew huge

**Check size**:
```bash
du -sh /tmp/agentmux/agentmux.db
agentmux memory list --scope shared | wc -l
```

**Prune by hand** (no CLI command yet):
```bash
sqlite3 /tmp/agentmux/agentmux.db \
  "DELETE FROM memory WHERE ts < strftime('%s','now','-30 days');"
sqlite3 /tmp/agentmux/agentmux.db "VACUUM;"
```

## Hook not firing

**Checklist**:

1. Is it executable? `chmod +x ~/.config/agentmux/hooks.d/on_task.sh`
2. Is the filename a recognized event prefix? (`on_task`, not `task`).
3. Test it manually: run it directly with env vars set.
4. Hooks run with a 10s timeout. Longer hooks are killed silently.
5. Put `exec >> /tmp/hook.log 2>&1` at the top to capture output.

## Starting over

Nuke everything:

```bash
agentmux stop
rm -rf /tmp/agentmux /tmp/agentmux.sock
rm -rf ~/.config/agentmux
agentmux install
agentmux daemon -d
```

## Reporting bugs

When filing issues include:

```bash
agentmux --version
agentmux status
uname -a
tmux -V
python3 --version
tail -50 /tmp/agentmux/broker.log
```
