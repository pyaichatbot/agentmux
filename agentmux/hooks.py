"""Hook system. Shell scripts in ~/.config/agentmux/hooks.d/ fire on events."""
from __future__ import annotations
import json
import logging
import os
import subprocess
import threading
from pathlib import Path
from typing import Dict, Any, Optional

from . import config as _config

logger = logging.getLogger("agentmux.hooks")


# Supported events:
#   on_register, on_unregister
#   on_task, on_ack, on_result, on_error, on_note
#   on_timeout, on_graph_done


def _hook_files(event: str) -> list[Path]:
    if not _config.HOOKS_DIR.exists():
        return []
    # Accept:  hooks.d/on_task.sh  OR  hooks.d/on_task/anything.sh
    direct = list(_config.HOOKS_DIR.glob(f"{event}*"))
    subdir = _config.HOOKS_DIR / event
    if subdir.is_dir():
        direct.extend(p for p in subdir.iterdir() if p.is_file())
    return sorted({p for p in direct if os.access(p, os.X_OK)})


def fire(event: str, payload: Dict[str, Any], timeout: float = 10.0) -> None:
    """Fire a hook asynchronously. Non-blocking."""
    hooks = _hook_files(event)
    if not hooks:
        return

    def _run() -> None:
        env = os.environ.copy()
        env["AGENTMUX_EVENT"] = event
        env["AGENTMUX_PAYLOAD"] = json.dumps(payload)
        # Flatten common fields
        for k in ("id", "kind", "from", "to", "ref", "task", "graph", "body"):
            if k in payload and payload[k] is not None:
                env[f"AGENTMUX_MSG_{k.upper()}"] = str(payload[k])
        data = json.dumps(payload).encode("utf-8")
        for hook in hooks:
            try:
                subprocess.run(
                    [str(hook)],
                    input=data,
                    env=env,
                    timeout=timeout,
                    capture_output=True,
                )
            except subprocess.TimeoutExpired:
                logger.warning("hook %s timed out", hook)
            except Exception as e:
                logger.warning("hook %s failed: %s", hook, e)

    t = threading.Thread(target=_run, daemon=True)
    t.start()


def install_default_hooks() -> None:
    """Install stub hook scripts user can edit."""
    _config.HOOKS_DIR.mkdir(parents=True, exist_ok=True)
    examples = {
        "on_task.sh.example": """#!/usr/bin/env bash
# Fires when any task is dispatched.
# $AGENTMUX_MSG_FROM, $AGENTMUX_MSG_TO, $AGENTMUX_MSG_ID, $AGENTMUX_MSG_BODY
# Full JSON payload on stdin.
echo "[hook on_task] $AGENTMUX_MSG_FROM -> $AGENTMUX_MSG_TO: $AGENTMUX_MSG_BODY" \\
  >> /tmp/agentmux/hooks.log
""",
        "on_timeout.sh.example": """#!/usr/bin/env bash
# Fires when a task is not acked before its deadline.
echo "[hook on_timeout] task $AGENTMUX_MSG_ID stalled" >> /tmp/agentmux/hooks.log
# Example: send desktop notification (Linux)
# notify-send "agentmux" "Task $AGENTMUX_MSG_ID timed out"
""",
        "on_error.sh.example": """#!/usr/bin/env bash
echo "[hook on_error] $AGENTMUX_MSG_FROM reported: $AGENTMUX_MSG_BODY" \\
  >> /tmp/agentmux/hooks.log
""",
    }
    for name, body in examples.items():
        p = _config.HOOKS_DIR / name
        if not p.exists():
            p.write_text(body)
