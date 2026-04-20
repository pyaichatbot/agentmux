"""Role definitions + enforcement. Loaded from roles.yaml if present."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set
import json

from . import config as _config
from .config import BUILTIN_ROLES


@dataclass
class Role:
    name: str
    description: str = ""
    allowed_kinds: Set[str] = field(default_factory=lambda: {"task", "ack", "result", "error", "note", "memory", "ping"})
    can_send_to: Set[str] = field(default_factory=set)  # empty = anyone
    system_prompt: str = ""


DEFAULT_ROLES: Dict[str, Role] = {
    "planner": Role(
        name="planner",
        description="Decomposes goals into tasks and assigns them.",
        allowed_kinds={"task", "ack", "note", "memory", "ping"},
        system_prompt=(
            "You are a PLANNER. Decompose the user's goal into discrete tasks. "
            "Send tasks to executor or reviewer. Do not write code yourself. "
            "Track progress and reassign on failure."
        ),
    ),
    "executor": Role(
        name="executor",
        description="Writes and modifies code. Executes tasks.",
        allowed_kinds={"ack", "result", "error", "note", "memory", "ping"},
        system_prompt=(
            "You are an EXECUTOR. Acknowledge every task within 30 seconds. "
            "Implement exactly what the planner asks. Return results with refs. "
            "If blocked, return an error, not a chat."
        ),
    ),
    "reviewer": Role(
        name="reviewer",
        description="Runs tests, reads diffs, critiques.",
        allowed_kinds={"ack", "result", "error", "task", "note", "memory", "ping"},
        system_prompt=(
            "You are a REVIEWER. Run tests. Read diffs. Return pass/fail with details. "
            "You may send follow-up tasks to the executor for fixes."
        ),
    ),
    "researcher": Role(
        name="researcher",
        description="Gathers information. Reads docs, web, code.",
        allowed_kinds={"ack", "result", "error", "note", "memory", "ping"},
        system_prompt=(
            "You are a RESEARCHER. Gather facts. Cite sources. "
            "Return structured findings. Do not execute code changes."
        ),
    ),
    "human": Role(
        name="human",
        description="The operator. Can do anything.",
        allowed_kinds={"task", "ack", "result", "error", "note", "memory", "ping"},
    ),
}


def load_roles() -> Dict[str, Role]:
    """Load roles from config file, merged with defaults."""
    roles = dict(DEFAULT_ROLES)
    if not _config.ROLES_FILE.exists():
        return roles
    try:
        # Minimal YAML-ish loader: fall back to JSON if yaml absent
        text = _config.ROLES_FILE.read_text()
        data = _parse_role_file(text)
        for name, cfg in data.items():
            roles[name] = Role(
                name=name,
                description=cfg.get("description", ""),
                allowed_kinds=set(cfg.get("allowed_kinds", DEFAULT_ROLES.get(name, Role(name=name)).allowed_kinds)),
                can_send_to=set(cfg.get("can_send_to", [])),
                system_prompt=cfg.get("system_prompt", ""),
            )
    except Exception:
        pass
    return roles


def _parse_role_file(text: str) -> Dict[str, dict]:
    """Parse YAML if available, else JSON."""
    try:
        import yaml  # type: ignore
        return yaml.safe_load(text) or {}
    except ImportError:
        return json.loads(text)


def check_permission(sender_role: Optional[str], recipient_role: Optional[str],
                     kind: str) -> Optional[str]:
    """Return error message if not permitted, else None."""
    roles = load_roles()
    if sender_role and sender_role in roles:
        r = roles[sender_role]
        if kind not in r.allowed_kinds:
            return f"role '{sender_role}' cannot send kind='{kind}'"
        if r.can_send_to and recipient_role and recipient_role not in r.can_send_to:
            return f"role '{sender_role}' cannot send to role '{recipient_role}'"
    return None


def system_prompt_for(role: str) -> str:
    roles = load_roles()
    r = roles.get(role)
    return r.system_prompt if r else ""


def write_default_roles_file() -> Path:
    """Write a starter roles.yaml the user can edit."""
    _config.ROLES_FILE.parent.mkdir(parents=True, exist_ok=True)
    content = """# agentmux roles.yaml
# Customize agent roles. Delete this file to use built-in defaults.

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
"""
    _config.ROLES_FILE.write_text(content)
    return _config.ROLES_FILE
