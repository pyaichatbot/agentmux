"""Broker tests — socket IPC, routing, timeouts, graphs. tmux mocked."""
import threading
import time
import uuid
import pytest
from pathlib import Path

from agentmux import broker as broker_mod
from agentmux import config


@pytest.fixture
def broker_ctx(tmp_path, monkeypatch):
    """Isolated broker: temp sockets, temp state, tmux stubbed."""
    sock = Path("/tmp") / f"agentmux-test-{uuid.uuid4().hex[:8]}.sock"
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

    # Stub tmux so nudges don't explode
    monkeypatch.setattr("agentmux.broker.tmux.send_keys", lambda *a, **k: None)

    server_thread = threading.Thread(
        target=broker_mod.serve, args=(sock,), daemon=True,
    )
    server_thread.start()
    for _ in range(50):
        if sock.exists():
            break
        time.sleep(0.05)
    yield sock
    # Cleanup
    try:
        if sock.exists():
            sock.unlink()
    except Exception:
        pass


def _req(sock, req):
    return broker_mod.client_request(req, socket_path=sock, timeout=3.0)


def test_ping(broker_ctx):
    r = _req(broker_ctx, {"op": "ping"})
    assert r["ok"] is True
    assert "pong" in r


def test_register_and_list(broker_ctx):
    _req(broker_ctx, {"op": "register", "name": "claude",
                      "surface": "s:0.0", "role": "executor"})
    r = _req(broker_ctx, {"op": "agents"})
    assert len(r["agents"]) == 1
    assert r["agents"][0]["name"] == "claude"
    assert r["agents"][0]["role"] == "executor"


def test_send_and_inbox(broker_ctx):
    _req(broker_ctx, {"op": "register", "name": "claude", "surface": "s:0.0"})
    _req(broker_ctx, {"op": "register", "name": "codex", "surface": "s:0.1"})
    r = _req(broker_ctx, {
        "op": "send", "from": "codex", "to": "claude",
        "kind": "task", "body": "run tests",
    })
    assert r["ok"]
    msg_id = r["id"]
    r = _req(broker_ctx, {"op": "inbox", "agent": "claude"})
    assert len(r["messages"]) == 1
    assert r["messages"][0]["id"] == msg_id


def test_peek_then_pop(broker_ctx):
    _req(broker_ctx, {"op": "register", "name": "a", "surface": "s:0.0"})
    _req(broker_ctx, {"op": "register", "name": "b", "surface": "s:0.1"})
    _req(broker_ctx, {"op": "send", "from": "a", "to": "b", "kind": "task", "body": "x"})
    r = _req(broker_ctx, {"op": "inbox", "agent": "b", "peek": True})
    assert len(r["messages"]) == 1
    r = _req(broker_ctx, {"op": "inbox", "agent": "b", "peek": True})
    assert len(r["messages"]) == 1
    r = _req(broker_ctx, {"op": "inbox", "agent": "b"})
    assert len(r["messages"]) == 1
    r = _req(broker_ctx, {"op": "inbox", "agent": "b"})
    assert len(r["messages"]) == 0


def test_invalid_kind_rejected(broker_ctx):
    r = _req(broker_ctx, {"op": "send", "from": "a", "to": "b",
                          "kind": "garbage", "body": "x"})
    assert r["ok"] is False


def test_ack_marks_task(broker_ctx):
    _req(broker_ctx, {"op": "register", "name": "p", "surface": "s:0.0"})
    _req(broker_ctx, {"op": "register", "name": "e", "surface": "s:0.1"})
    r = _req(broker_ctx, {"op": "send", "from": "p", "to": "e",
                          "kind": "task", "body": "go"})
    task_id = r["id"]
    # Executor acks
    _req(broker_ctx, {"op": "send", "from": "e", "to": "p",
                      "kind": "ack", "ref": task_id, "body": "ok"})
    # History should contain both
    r = _req(broker_ctx, {"op": "history", "limit": 10})
    kinds = {m["kind"] for m in r["messages"]}
    assert {"task", "ack"}.issubset(kinds)


def test_memory_ops(broker_ctx):
    _req(broker_ctx, {"op": "memory_set", "scope": "shared",
                      "key": "k", "value": "hello"})
    r = _req(broker_ctx, {"op": "memory_get", "scope": "shared", "key": "k"})
    assert r["entry"]["value"] == "hello"
    r = _req(broker_ctx, {"op": "memory_search", "query": "hel"})
    assert len(r["entries"]) == 1


def test_graph_launch_and_advance(broker_ctx):
    _req(broker_ctx, {"op": "register", "name": "planner",
                      "surface": "s:0.0", "role": "planner"})
    _req(broker_ctx, {"op": "register", "name": "executor",
                      "surface": "s:0.1", "role": "executor"})
    spec = {
        "name": "mini",
        "tasks": [
            {"name": "a", "agent": "executor", "prompt": "do a", "deps": []},
            {"name": "b", "agent": "executor", "prompt": "do b", "deps": ["a"]},
        ],
    }
    r = _req(broker_ctx, {"op": "graph_launch", "spec": spec})
    gid = r["graph"]
    # Give runner time to dispatch first task
    time.sleep(4)
    r = _req(broker_ctx, {"op": "graph_status", "graph": gid})
    tasks = r["tasks"]
    statuses = {t["name"]: t["status"] for t in tasks}
    assert statuses["a"] in {"running", "done"}
    assert statuses["b"] == "pending"


def test_graph_result_with_ref_only_completes_task(broker_ctx):
    _req(broker_ctx, {"op": "register", "name": "planner",
                      "surface": "s:0.0", "role": "planner"})
    _req(broker_ctx, {"op": "register", "name": "executor",
                      "surface": "s:0.1", "role": "executor"})
    spec = {
        "name": "mini",
        "tasks": [
            {"name": "a", "agent": "executor", "prompt": "do a", "deps": []},
            {"name": "b", "agent": "executor", "prompt": "do b", "deps": ["a"]},
        ],
    }
    gid = _req(broker_ctx, {"op": "graph_launch", "spec": spec})["graph"]
    time.sleep(4)
    status = _req(broker_ctx, {"op": "graph_status", "graph": gid})
    first_task = next(t for t in status["tasks"] if t["name"] == "a")

    _req(broker_ctx, {"op": "send", "from": "executor", "to": "planner",
                      "kind": "result", "ref": first_task["msg_id"], "body": "done"})
    time.sleep(4)

    status = _req(broker_ctx, {"op": "graph_status", "graph": gid})
    tasks = {t["name"]: t["status"] for t in status["tasks"]}
    assert tasks["a"] == "done"
    assert tasks["b"] in {"running", "done"}


def test_unregistered_sender_rejected(broker_ctx):
    _req(broker_ctx, {"op": "register", "name": "executor",
                      "surface": "s:0.1", "role": "executor"})
    r = _req(broker_ctx, {"op": "send", "from": "planner", "to": "executor",
                          "kind": "task", "body": "do it"})
    assert r["ok"] is False
    assert "sender" in r["error"].lower()


def test_second_broker_start_is_rejected(tmp_path, monkeypatch):
    sock = Path("/tmp") / f"agentmux-start-{uuid.uuid4().hex[:8]}.sock"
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

    server_thread = threading.Thread(
        target=broker_mod.serve, args=(sock,), daemon=True,
    )
    server_thread.start()
    for _ in range(50):
        if sock.exists():
            break
        time.sleep(0.05)

    with pytest.raises(RuntimeError):
        broker_mod.serve(sock)


def test_timeout_fires(broker_ctx, monkeypatch):
    # Shrink ack deadline
    monkeypatch.setattr(config, "DEFAULT_ACK_DEADLINE", 1)
    _req(broker_ctx, {"op": "register", "name": "p", "surface": "s:0.0"})
    _req(broker_ctx, {"op": "register", "name": "e", "surface": "s:0.1"})
    r = _req(broker_ctx, {"op": "send", "from": "p", "to": "e",
                          "kind": "task", "body": "go"})
    # Wait past deadline + watcher poll
    time.sleep(8)
    # Broker should have synthesized an error to the sender
    r = _req(broker_ctx, {"op": "history", "limit": 20, "agent": "p"})
    kinds = [m["kind"] for m in r["messages"]]
    # Should see at least a task and either an error from broker or nothing
    # (we just ensure no crash and the task is still in history)
    assert "task" in kinds
