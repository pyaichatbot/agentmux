"""End-to-end broker workflows using the real Unix socket server."""
import threading
import time
import uuid
from pathlib import Path

import pytest

from agentmux import broker as broker_mod
from agentmux import config


@pytest.fixture
def broker_server(tmp_path, monkeypatch):
    sock = Path("/tmp") / f"agentmux-e2e-{uuid.uuid4().hex[:8]}.sock"
    state = tmp_path / "state"
    monkeypatch.setattr(config, "SOCKET_PATH", sock)
    monkeypatch.setattr(config, "STATE_DIR", state)
    monkeypatch.setattr(config, "LOG_DIR", state / "logs")
    monkeypatch.setattr(config, "REGISTRY_FILE", state / "registry.json")
    monkeypatch.setattr(config, "GRAPH_DIR", state / "graphs")
    monkeypatch.setattr(config, "MEMORY_DIR", state / "memory")
    monkeypatch.setattr(config, "PID_FILE", state / "broker.pid")
    monkeypatch.setattr(config, "HOOKS_DIR", tmp_path / "hooks")
    config.ensure_dirs()
    monkeypatch.setattr("agentmux.broker.tmux.send_keys", lambda *a, **k: None)

    server_thread = threading.Thread(target=broker_mod.serve, args=(sock,), daemon=True)
    server_thread.start()
    for _ in range(50):
        if sock.exists():
            break
        time.sleep(0.05)
    yield sock
    try:
        if sock.exists():
            sock.unlink()
    except Exception:
        pass


def _req(sock, req):
    return broker_mod.client_request(req, socket_path=sock, timeout=3.0)


def test_e2e_graph_success_flow(broker_server):
    _req(broker_server, {"op": "register", "name": "planner", "surface": "s:0.0", "role": "planner"})
    _req(broker_server, {"op": "register", "name": "executor", "surface": "s:0.1", "role": "executor"})
    spec = {
        "name": "success",
        "tasks": [{"name": "implement", "agent": "executor", "prompt": "ship it", "deps": []}],
    }
    gid = _req(broker_server, {"op": "graph_launch", "spec": spec})["graph"]
    time.sleep(4)

    inbox = _req(broker_server, {"op": "inbox", "agent": "executor"})
    [task_msg] = inbox["messages"]
    _req(broker_server, {"op": "send", "from": "executor", "to": "planner",
                         "kind": "ack", "ref": task_msg["id"], "body": "ack"})
    _req(broker_server, {"op": "send", "from": "executor", "to": "planner",
                         "kind": "result", "ref": task_msg["id"], "body": "done"})
    time.sleep(4)

    status = _req(broker_server, {"op": "graph_status", "graph": gid})
    assert status["graph"]["status"] == "done"
    assert status["tasks"][0]["status"] == "done"
    assert status["tasks"][0]["result"] == "done"


def test_e2e_graph_timeout_failure_flow(broker_server, monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_ACK_DEADLINE", 1)
    _req(broker_server, {"op": "register", "name": "planner", "surface": "s:0.0", "role": "planner"})
    _req(broker_server, {"op": "register", "name": "executor", "surface": "s:0.1", "role": "executor"})
    spec = {
        "name": "timeout",
        "tasks": [{"name": "implement", "agent": "executor", "prompt": "ship it", "deps": []}],
    }
    gid = _req(broker_server, {"op": "graph_launch", "spec": spec})["graph"]
    time.sleep(8)

    status = _req(broker_server, {"op": "graph_status", "graph": gid})
    assert status["graph"]["status"] == "failed"
    assert status["tasks"][0]["status"] == "failed"
    assert "received no ack" in status["tasks"][0]["error"]
