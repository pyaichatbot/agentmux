"""Graph tests — validation, cycles, DOT rendering."""
import pytest
from agentmux.graph import validate_spec, materialize, render_dot, render_ascii
from agentmux.store import Store


def test_validate_ok():
    spec = {
        "name": "g",
        "tasks": [
            {"name": "a", "agent": "x", "prompt": "do a", "deps": []},
            {"name": "b", "agent": "y", "prompt": "do b", "deps": ["a"]},
        ],
    }
    validate_spec(spec)  # should not raise


def test_validate_missing_field():
    with pytest.raises(ValueError):
        validate_spec({"tasks": [{"name": "a"}]})


def test_validate_duplicate_name():
    with pytest.raises(ValueError):
        validate_spec({"tasks": [
            {"name": "a", "agent": "x", "prompt": "p"},
            {"name": "a", "agent": "y", "prompt": "q"},
        ]})


def test_validate_unknown_dep():
    with pytest.raises(ValueError):
        validate_spec({"tasks": [
            {"name": "a", "agent": "x", "prompt": "p", "deps": ["ghost"]},
        ]})


def test_validate_cycle():
    spec = {"tasks": [
        {"name": "a", "agent": "x", "prompt": "p", "deps": ["b"]},
        {"name": "b", "agent": "x", "prompt": "p", "deps": ["a"]},
    ]}
    with pytest.raises(ValueError):
        validate_spec(spec)


def test_materialize(tmp_path):
    store = Store(path=tmp_path / "g.db")
    spec = {"name": "test", "tasks": [
        {"name": "a", "agent": "x", "prompt": "do a", "deps": []},
        {"name": "b", "agent": "y", "prompt": "do b", "deps": ["a"]},
    ]}
    gid = materialize(store, spec)
    assert len(gid) == 12
    tasks = store.get_tasks(gid)
    assert len(tasks) == 2
    # deps should be task ids, not names
    b_task = next(t for t in tasks if t["name"] == "b")
    a_task = next(t for t in tasks if t["name"] == "a")
    assert b_task["deps"] == [a_task["id"]]


def test_render_dot_and_ascii(tmp_path):
    store = Store(path=tmp_path / "r.db")
    spec = {"name": "test", "tasks": [
        {"name": "a", "agent": "x", "prompt": "p", "deps": []},
    ]}
    gid = materialize(store, spec)
    dot = render_dot(store, gid)
    assert "digraph" in dot
    assert '"a"' in dot
    ascii_out = render_ascii(store, gid)
    assert "Graph:" in ascii_out
    assert "pending" in ascii_out
