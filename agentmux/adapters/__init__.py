"""Agent CLI adapters. Import any adapter module to register it."""
from .base import Adapter, register, get, list_adapters, REGISTRY

# Auto-import to populate registry
from . import claude, codex, aider, gemini, cursor, shell  # noqa: F401

__all__ = ["Adapter", "register", "get", "list_adapters", "REGISTRY"]
