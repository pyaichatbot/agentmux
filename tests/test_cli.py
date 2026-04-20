"""CLI tests — parser and spawn contract."""
import argparse
import io
from contextlib import redirect_stderr, redirect_stdout

import pytest

from agentmux.cli import build_parser, cmd_daemon, cmd_graph_status, cmd_spawn
from agentmux.adapters.base import Adapter


class FakeAdapter(Adapter):
    def __init__(self) -> None:
        super().__init__(
            name="fake",
            command="fake-agent",
            args=["--interactive"],
            env={"FAKE_FLAG": "1"},
            pre_prompt="read AGENTS.md first",
        )


def test_parser_builds():
    p = build_parser()
    assert p is not None


def test_help_runs():
    p = build_parser()
    try:
        p.parse_args(["--help"])
    except SystemExit as e:
        assert e.code == 0


def test_subcommand_parsing():
    p = build_parser()
    args = p.parse_args(["send", "--from", "a", "--to", "b",
                         "--kind", "task", "hello"])
    assert args.sender == "a"
    assert args.to == "b"
    assert args.kind == "task"
    assert args.body == "hello"


def test_graph_subcommand():
    p = build_parser()
    args = p.parse_args(["graph", "run", "spec.yaml", "--wait"])
    assert args.spec == "spec.yaml"
    assert args.wait is True


def test_memory_subcommand():
    p = build_parser()
    args = p.parse_args(["memory", "set", "shared", "k", "v"])
    assert args.scope == "shared"
    assert args.key == "k"
    assert args.value == "v"


def test_spawn_applies_adapter_env_and_pre_prompt(monkeypatch):
    pane = type("Pane", (), {"target": "s:1.0"})()
    seen = {"env": None, "keys": []}

    monkeypatch.setattr("agentmux.cli.tmux.is_available", lambda: True)
    monkeypatch.setattr("agentmux.cli.get_adapter", lambda name: FakeAdapter())
    monkeypatch.setattr("agentmux.cli.tmux.new_window",
                        lambda session, name, env=None: seen.update({"env": env}) or pane)
    monkeypatch.setattr("agentmux.cli.tmux.send_keys",
                        lambda target, text, enter=True: seen["keys"].append((target, text, enter)))
    monkeypatch.setattr("agentmux.cli._req", lambda req, timeout=10.0: {"ok": True})

    args = argparse.Namespace(
        name="codex",
        session="agentmux",
        adapter="fake",
        role="planner",
        run=None,
    )

    assert cmd_spawn(args) == 0
    assert seen["env"]["FAKE_FLAG"] == "1"
    assert ("s:1.0", "fake-agent --interactive", True) in seen["keys"]
    assert ("s:1.0", "read AGENTS.md first", True) in seen["keys"]


def test_cmd_daemon_reports_duplicate_broker(monkeypatch):
    monkeypatch.setattr("agentmux.cli.broker_mod.serve",
                        lambda: (_ for _ in ()).throw(RuntimeError("broker already running")))
    stderr = io.StringIO()
    with redirect_stderr(stderr):
        rc = cmd_daemon(argparse.Namespace(detach=False))
    assert rc == 1
    assert "broker already running" in stderr.getvalue()


def test_graph_status_shows_failure_reason(monkeypatch):
    monkeypatch.setattr("agentmux.cli._req", lambda req: {
        "ok": True,
        "graph": {"id": "g1", "name": "demo", "status": "failed"},
        "tasks": [{
            "status": "failed",
            "name": "implement",
            "agent": "executor",
            "msg_id": "m1",
            "error": "tests failed",
            "result": None,
        }],
    })
    stdout = io.StringIO()
    with redirect_stdout(stdout):
        rc = cmd_graph_status(argparse.Namespace(graph="g1", json=False))
    assert rc == 0
    assert "tests failed" in stdout.getvalue()
