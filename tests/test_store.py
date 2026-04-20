"""Store tests — pure SQLite, no broker/tmux."""
import time
import pytest
from pathlib import Path
from agentmux.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(path=tmp_path / "test.db")


def test_register_and_list(store):
    store.register_agent("claude", "s:0.0", role="executor", session="s")
    store.register_agent("codex", "s:0.1", role="planner", session="s")
    agents = store.list_agents()
    assert len(agents) == 2
    names = {a["name"] for a in agents}
    assert names == {"claude", "codex"}


def test_register_upserts(store):
    store.register_agent("x", "s:0.0", role="a")
    store.register_agent("x", "s:0.1", role="b")
    a = store.get_agent("x")
    assert a["surface"] == "s:0.1"
    assert a["role"] == "b"


def test_unregister(store):
    store.register_agent("x", "s:0.0")
    store.unregister_agent("x")
    assert store.get_agent("x") is None


def test_save_and_pop_inbox(store):
    msg = {
        "id": "abc123", "kind": "task", "from": "p", "to": "e",
        "body": "do it", "ts": time.time(), "ref": None, "task": None,
        "graph": None, "deadline": None, "meta": {},
    }
    store.save_message(msg)
    popped = store.pop_inbox("e")
    assert len(popped) == 1
    assert popped[0]["id"] == "abc123"
    # Second pop is empty
    assert store.pop_inbox("e") == []


def test_peek_does_not_consume(store):
    msg = {"id": "m1", "kind": "task", "from": "p", "to": "e",
           "body": "x", "ts": time.time(), "ref": None, "task": None,
           "graph": None, "deadline": None, "meta": {}}
    store.save_message(msg)
    assert len(store.peek_inbox("e")) == 1
    assert len(store.peek_inbox("e")) == 1
    assert len(store.pop_inbox("e")) == 1
    assert store.peek_inbox("e") == []


def test_mark_acked_and_completed(store):
    msg = {"id": "t1", "kind": "task", "from": "p", "to": "e",
           "body": "x", "ts": time.time() - 100, "ref": None, "task": None,
           "graph": None, "deadline": None, "meta": {}}
    store.save_message(msg)
    assert len(store.pending_tasks_awaiting_ack(time.time())) == 1
    store.mark_acked("t1")
    assert len(store.pending_tasks_awaiting_ack(time.time())) == 0


def test_graph_and_tasks(store):
    store.create_graph("g1", "test", {"tasks": []})
    store.add_task("t1", "g1", "plan", "planner", "plan it", deps=[])
    store.add_task("t2", "g1", "impl", "executor", "build", deps=["t1"])
    tasks = store.get_tasks("g1")
    assert len(tasks) == 2
    ready = store.ready_tasks("g1")
    assert len(ready) == 1
    assert ready[0]["name"] == "plan"
    # Complete t1, t2 becomes ready
    store.set_task_status("t1", "done", result="done")
    ready = store.ready_tasks("g1")
    assert len(ready) == 1
    assert ready[0]["name"] == "impl"


def test_memory(store):
    store.memory_set("shared", "api_url", "http://x", author="planner")
    assert store.memory_get("shared", "api_url")["value"] == "http://x"
    store.memory_set("shared", "api_url", "http://y")
    assert store.memory_get("shared", "api_url")["value"] == "http://y"
    results = store.memory_search("api")
    assert len(results) == 1


def test_recent_messages_filter(store):
    for i, (sender, recipient) in enumerate([("a", "b"), ("b", "a"), ("c", "d")]):
        store.save_message({
            "id": f"m{i}", "kind": "note", "from": sender, "to": recipient,
            "body": "", "ts": time.time() + i, "ref": None, "task": None,
            "graph": None, "deadline": None, "meta": {},
        })
    msgs = store.recent_messages(agent="a")
    assert len(msgs) == 2
    msgs_all = store.recent_messages()
    assert len(msgs_all) == 3
