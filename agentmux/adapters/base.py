"""Base adapter. Each agent CLI (Claude Code, Codex, Aider, etc.) gets one."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Type


@dataclass
class Adapter:
    name: str                        # agent identifier (e.g. 'claude')
    command: str                     # CLI to launch (e.g. 'claude')
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    description: str = ""
    # Optional: a system prompt snippet to prepend to the agent on first message
    pre_prompt: str = ""

    def launch_cmd(self) -> str:
        """Full shell command to start agent inside tmux pane."""
        parts = [self.command] + list(self.args)
        return " ".join(parts)


REGISTRY: Dict[str, Type[Adapter]] = {}


def register(name: str):
    def deco(cls: Type[Adapter]):
        REGISTRY[name] = cls
        return cls
    return deco


def get(name: str) -> Optional[Adapter]:
    """Return an adapter instance by name; None if unknown."""
    cls = REGISTRY.get(name)
    return cls() if cls else None


def list_adapters() -> List[str]:
    return sorted(REGISTRY.keys())
