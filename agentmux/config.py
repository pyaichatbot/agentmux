"""Central config: paths, defaults, env vars."""
from __future__ import annotations
import os
from pathlib import Path

# Socket + state paths (overridable via env)
SOCKET_PATH = Path(os.environ.get("AGENTMUX_SOCK", "/tmp/agentmux.sock"))
STATE_DIR = Path(os.environ.get("AGENTMUX_STATE", "/tmp/agentmux"))
LOG_DIR = STATE_DIR / "logs"
REGISTRY_FILE = STATE_DIR / "registry.json"
GRAPH_DIR = STATE_DIR / "graphs"
MEMORY_DIR = STATE_DIR / "memory"
PID_FILE = STATE_DIR / "broker.pid"

# User config
CONFIG_DIR = Path(os.environ.get("AGENTMUX_CONFIG", str(Path.home() / ".config" / "agentmux")))
HOOKS_DIR = CONFIG_DIR / "hooks.d"
ROLES_FILE = CONFIG_DIR / "roles.yaml"

# Defaults
DEFAULT_SESSION = os.environ.get("AGENTMUX_SESSION", "agentmux")
DEFAULT_TASK_TIMEOUT = int(os.environ.get("AGENTMUX_TIMEOUT", "300"))  # seconds
DEFAULT_POLL_INTERVAL = int(os.environ.get("AGENTMUX_POLL", "5"))
DEFAULT_ACK_DEADLINE = int(os.environ.get("AGENTMUX_ACK_DEADLINE", "30"))

# Valid roles (suggested; not enforced unless roles.yaml exists)
BUILTIN_ROLES = {"planner", "executor", "reviewer", "researcher", "human"}

# Valid message kinds
VALID_KINDS = {"task", "ack", "result", "error", "ping", "note", "memory"}


def ensure_dirs() -> None:
    """Create all required directories on startup."""
    for d in (STATE_DIR, LOG_DIR, GRAPH_DIR, MEMORY_DIR, CONFIG_DIR, HOOKS_DIR):
        d.mkdir(parents=True, exist_ok=True)
