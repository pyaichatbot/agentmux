"""Shared pytest fixtures."""
import pytest
from pathlib import Path


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Ensure each test gets its own config/state dirs."""
    from agentmux import config
    monkeypatch.setattr(config, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(config, "LOG_DIR", tmp_path / "state" / "logs")
    monkeypatch.setattr(config, "REGISTRY_FILE", tmp_path / "state" / "registry.json")
    monkeypatch.setattr(config, "GRAPH_DIR", tmp_path / "state" / "graphs")
    monkeypatch.setattr(config, "MEMORY_DIR", tmp_path / "state" / "memory")
    monkeypatch.setattr(config, "PID_FILE", tmp_path / "state" / "broker.pid")
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(config, "HOOKS_DIR", tmp_path / "cfg" / "hooks.d")
    monkeypatch.setattr(config, "ROLES_FILE", tmp_path / "cfg" / "roles.yaml")
    (tmp_path / "state").mkdir(parents=True, exist_ok=True)
    (tmp_path / "cfg").mkdir(parents=True, exist_ok=True)
    yield
