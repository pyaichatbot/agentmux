"""agentmux CLI. All subcommands."""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from . import broker as broker_mod
from . import config, tmux, hooks, graph as graph_mod
from .adapters import get as get_adapter, list_adapters
from .roles import write_default_roles_file, system_prompt_for, load_roles
from .store import Store
from .templates import AGENTS_MD, EXAMPLE_GRAPH_YAML, EXAMPLE_GRAPH_JSON


# ---------- helpers ----------
def _req(req: dict, timeout: float = 10.0) -> dict:
    try:
        return broker_mod.client_request(req, timeout=timeout)
    except FileNotFoundError:
        print("broker not running. start it with: agentmux daemon", file=sys.stderr)
        sys.exit(2)
    except ConnectionRefusedError:
        print("broker socket exists but not accepting. restart with: agentmux daemon",
              file=sys.stderr)
        sys.exit(2)


def _detect_surface() -> Optional[str]:
    return os.environ.get("AGENTMUX_SURFACE") or tmux.current_pane_target()


def _print_json(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


# ---------- commands ----------
def cmd_daemon(args: argparse.Namespace) -> int:
    import logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.detach:
        # Double-fork daemonize
        if os.fork() != 0:
            return 0
        os.setsid()
        if os.fork() != 0:
            os._exit(0)
        log = open(config.STATE_DIR / "broker.log", "a")
        os.dup2(log.fileno(), 1)
        os.dup2(log.fileno(), 2)
    try:
        broker_mod.serve()
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    if not config.PID_FILE.exists():
        print("broker not running")
        return 0
    try:
        pid = int(config.PID_FILE.read_text().strip())
        os.kill(pid, 15)
        print(f"sent SIGTERM to broker pid={pid}")
    except (ValueError, ProcessLookupError) as e:
        print(f"could not stop: {e}")
        return 1
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    info = {
        "workspace": os.environ.get("AGENTMUX_WORKSPACE_ID"),
        "agent": os.environ.get("AGENTMUX_AGENT"),
        "role": os.environ.get("AGENTMUX_ROLE"),
        "surface": _detect_surface(),
        "socket": str(config.SOCKET_PATH),
        "state_dir": str(config.STATE_DIR),
        "config_dir": str(config.CONFIG_DIR),
        "tmux_available": tmux.is_available(),
    }
    info["broker"] = "up" if broker_mod.is_running() else "down"
    if info["broker"] == "up":
        try:
            r = _req({"op": "agents"}, timeout=1.0)
            info["agent_count"] = len(r.get("agents", []))
        except Exception:
            pass
    _print_json(info)
    return 0


def cmd_spawn(args: argparse.Namespace) -> int:
    """Create a new surface for an agent and register it."""
    if not tmux.is_available():
        print("tmux required. install it first.", file=sys.stderr)
        return 1

    adapter_name = args.adapter or "shell"
    adapter = get_adapter(adapter_name)
    if not adapter:
        print(f"unknown adapter: {adapter_name}. available: {list_adapters()}",
              file=sys.stderr)
        return 1

    env = {
        "AGENTMUX_AGENT": args.name,
        "AGENTMUX_WORKSPACE_ID": args.session,
        "AGENTMUX_SOCK": str(config.SOCKET_PATH),
    }
    env.update(adapter.env)
    if args.role:
        env["AGENTMUX_ROLE"] = args.role

    pane = tmux.new_window(args.session, args.name, env=env)
    env["AGENTMUX_SURFACE"] = pane.target

    # Register
    r = _req({
        "op": "register",
        "name": args.name,
        "surface": pane.target,
        "role": args.role,
        "session": args.session,
    })
    if not r.get("ok"):
        print(f"register failed: {r.get('error')}", file=sys.stderr)
        return 1

    # Launch command (adapter CLI or custom)
    launch_cmd = args.run or adapter.launch_cmd()
    if launch_cmd and launch_cmd != "bash":
        tmux.send_keys(pane.target, launch_cmd, enter=True)
    if adapter.pre_prompt:
        tmux.send_keys(pane.target, adapter.pre_prompt, enter=True)

    _print_json({
        "agent": args.name,
        "surface": pane.target,
        "role": args.role,
        "adapter": adapter_name,
    })
    return 0


def cmd_register(args: argparse.Namespace) -> int:
    surface = args.surface or _detect_surface()
    if not surface:
        print("no surface. pass --surface or run inside tmux.", file=sys.stderr)
        return 1
    r = _req({
        "op": "register",
        "name": args.name,
        "surface": surface,
        "role": args.role,
        "session": os.environ.get("AGENTMUX_WORKSPACE_ID"),
    })
    _print_json(r)
    return 0 if r.get("ok") else 1


def cmd_unregister(args: argparse.Namespace) -> int:
    r = _req({"op": "unregister", "name": args.name})
    _print_json(r)
    return 0 if r.get("ok") else 1


def cmd_agents(args: argparse.Namespace) -> int:
    r = _req({"op": "agents"})
    if args.json:
        _print_json(r.get("agents", []))
        return 0
    agents = r.get("agents", [])
    if not agents:
        print("no agents registered")
        return 0
    print(f"{'NAME':<16} {'ROLE':<12} {'SURFACE':<22} {'LAST SEEN':<14}")
    print("-" * 66)
    for a in agents:
        last = a.get("last_seen")
        last_s = f"{time.time() - last:.0f}s ago" if last else "-"
        print(f"{a['name']:<16} {(a.get('role') or '-'):<12} "
              f"{a['surface']:<22} {last_s:<14}")
    return 0


def cmd_send(args: argparse.Namespace) -> int:
    body = args.body
    if body == "-":
        body = sys.stdin.read()
    req = {
        "op": "send",
        "from": args.sender,
        "to": args.to,
        "kind": args.kind,
        "body": body,
    }
    if args.ref:
        req["ref"] = args.ref
    if args.task:
        req["task"] = args.task
    if args.graph:
        req["graph"] = args.graph
    if args.meta:
        try:
            req["meta"] = json.loads(args.meta)
        except json.JSONDecodeError:
            print("--meta must be valid JSON", file=sys.stderr)
            return 1
    r = _req(req)
    _print_json(r)
    return 0 if r.get("ok") else 1


def cmd_inbox(args: argparse.Namespace) -> int:
    agent = args.agent or os.environ.get("AGENTMUX_AGENT")
    if not agent:
        print("no agent. set AGENTMUX_AGENT or pass --agent.", file=sys.stderr)
        return 1
    r = _req({"op": "inbox", "agent": agent, "peek": args.peek})
    msgs = r.get("messages", [])
    if args.json:
        _print_json(msgs)
        return 0
    if not msgs:
        print("(empty)")
        return 0
    for m in msgs:
        ref = f" ref={m['ref']}" if m.get("ref") else ""
        print(f"[{m['kind']}] {m['from']} -> {m['to']} id={m['id']}{ref}")
        print(m.get("body", ""))
        print("---")
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    req = {"op": "history", "limit": args.limit}
    if args.agent:
        req["agent"] = args.agent
    r = _req(req)
    msgs = r.get("messages", [])
    if args.json:
        _print_json(msgs)
        return 0
    for m in reversed(msgs):
        t = time.strftime("%H:%M:%S", time.localtime(m["ts"]))
        body = (m.get("body") or "").replace("\n", " ")[:80]
        ref = f" ref={m['ref'][:8]}" if m.get("ref") else ""
        print(f"{t} [{m['kind']:<7}] {m['from']:<10} -> {m['to']:<10} {body}{ref}")
    return 0


def cmd_capture(args: argparse.Namespace) -> int:
    print(tmux.capture(args.surface, lines=args.lines))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    """Initialize project. Write AGENTS.md."""
    path = Path(args.path or "AGENTS.md")
    if path.exists() and not args.force:
        print(f"{path} exists. use --force to overwrite.", file=sys.stderr)
        return 1
    path.write_text(AGENTS_MD)
    print(f"wrote {path}")
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    """Install default configs: hooks, roles, example graphs."""
    config.ensure_dirs()
    hooks.install_default_hooks()
    print(f"hooks: {config.HOOKS_DIR}")
    if not config.ROLES_FILE.exists() or args.force:
        write_default_roles_file()
        print(f"roles: {config.ROLES_FILE}")
    examples_dir = config.CONFIG_DIR / "examples"
    examples_dir.mkdir(exist_ok=True)
    (examples_dir / "graph.yaml").write_text(EXAMPLE_GRAPH_YAML)
    (examples_dir / "graph.json").write_text(EXAMPLE_GRAPH_JSON)
    print(f"examples: {examples_dir}")
    return 0


# ---------- graph subcommands ----------
def cmd_graph_run(args: argparse.Namespace) -> int:
    spec_path = Path(args.spec)
    if not spec_path.exists():
        print(f"spec not found: {spec_path}", file=sys.stderr)
        return 1
    spec = graph_mod.load_graph_spec(spec_path)
    r = _req({"op": "graph_launch", "spec": spec, "name": args.name or spec.get("name")})
    if not r.get("ok"):
        print(f"launch failed: {r.get('error')}", file=sys.stderr)
        return 1
    print(f"graph launched: {r['graph']}")
    if args.wait:
        return _wait_for_graph(r["graph"], args.timeout)
    return 0


def _wait_for_graph(graph_id: str, timeout: int) -> int:
    start = time.time()
    while time.time() - start < timeout:
        r = _req({"op": "graph_status", "graph": graph_id})
        if not r.get("ok"):
            print(r.get("error"))
            return 1
        status = r["graph"]["status"]
        if status in {"done", "failed"}:
            print(f"graph {graph_id}: {status}")
            return 0 if status == "done" else 1
        time.sleep(2)
    print(f"graph {graph_id}: timed out after {timeout}s")
    return 1


def cmd_graph_status(args: argparse.Namespace) -> int:
    r = _req({"op": "graph_status", "graph": args.graph})
    if not r.get("ok"):
        print(r.get("error"), file=sys.stderr)
        return 1
    if args.json:
        _print_json(r)
        return 0
    g = r["graph"]
    tasks = r["tasks"]
    print(f"Graph: {g['id']}  name={g['name']}  status={g['status']}")
    print("-" * 70)
    print(f"{'STATUS':<10} {'TASK':<20} {'AGENT':<12} {'DETAIL'}")
    for t in tasks:
        detail = t.get("error") or t.get("result") or t.get("msg_id") or "-"
        detail = str(detail).replace("\n", " ")[:60]
        print(f"{t['status']:<10} {t['name']:<20} {t['agent']:<12} {detail}")
    return 0


def cmd_graph_list(args: argparse.Namespace) -> int:
    r = _req({"op": "graph_list"})
    graphs = r.get("graphs", [])
    if args.json:
        _print_json(graphs)
        return 0
    if not graphs:
        print("no graphs")
        return 0
    print(f"{'ID':<14} {'NAME':<28} {'STATUS':<10} CREATED")
    print("-" * 70)
    for g in graphs:
        t = time.strftime("%Y-%m-%d %H:%M", time.localtime(g["created_at"]))
        print(f"{g['id']:<14} {g['name'][:27]:<28} {g['status']:<10} {t}")
    return 0


def cmd_graph_render(args: argparse.Namespace) -> int:
    store = Store()
    if args.format == "dot":
        print(graph_mod.render_dot(store, args.graph))
    else:
        print(graph_mod.render_ascii(store, args.graph))
    return 0


# ---------- memory subcommands ----------
def cmd_memory_set(args: argparse.Namespace) -> int:
    value = args.value
    if value == "-":
        value = sys.stdin.read()
    r = _req({
        "op": "memory_set",
        "scope": args.scope,
        "key": args.key,
        "value": value,
        "author": os.environ.get("AGENTMUX_AGENT"),
    })
    _print_json(r)
    return 0 if r.get("ok") else 1


def cmd_memory_get(args: argparse.Namespace) -> int:
    r = _req({"op": "memory_get", "scope": args.scope, "key": args.key})
    if not r.get("ok"):
        print(r.get("error"), file=sys.stderr)
        return 1
    entry = r.get("entry")
    if not entry:
        print("(not found)")
        return 1
    if args.raw:
        print(entry["value"])
    else:
        _print_json(entry)
    return 0


def cmd_memory_list(args: argparse.Namespace) -> int:
    req = {"op": "memory_list"}
    if args.scope:
        req["scope"] = args.scope
    r = _req(req)
    entries = r.get("entries", [])
    if args.json:
        _print_json(entries)
        return 0
    for e in entries:
        t = time.strftime("%Y-%m-%d %H:%M", time.localtime(e["ts"]))
        preview = (e["value"] or "")[:60].replace("\n", " ")
        print(f"{t}  [{e['scope']}/{e['key']}]  {preview}")
    return 0


def cmd_memory_search(args: argparse.Namespace) -> int:
    req = {"op": "memory_search", "query": args.query}
    if args.scope:
        req["scope"] = args.scope
    r = _req(req)
    entries = r.get("entries", [])
    if args.json:
        _print_json(entries)
        return 0
    for e in entries:
        t = time.strftime("%Y-%m-%d %H:%M", time.localtime(e["ts"]))
        preview = (e["value"] or "")[:80].replace("\n", " ")
        print(f"{t}  [{e['scope']}/{e['key']}]  {preview}")
    return 0


# ---------- role / adapter info ----------
def cmd_roles(args: argparse.Namespace) -> int:
    roles = load_roles()
    for name, role in roles.items():
        print(f"* {name}: {role.description}")
        print(f"    kinds: {sorted(role.allowed_kinds)}")
        if role.can_send_to:
            print(f"    can send to: {sorted(role.can_send_to)}")
    return 0


def cmd_adapters(args: argparse.Namespace) -> int:
    for name in list_adapters():
        a = get_adapter(name)
        print(f"* {name}: {a.description}  (cmd: {a.launch_cmd()})")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    from . import dashboard
    dashboard.launch()
    return 0


def cmd_attach(args: argparse.Namespace) -> int:
    """Attach to the tmux session."""
    session = args.session
    if not tmux.session_exists(session):
        print(f"session '{session}' not found", file=sys.stderr)
        return 1
    os.execvp("tmux", ["tmux", "attach", "-t", session])
    return 0


def cmd_kill(args: argparse.Namespace) -> int:
    """Tear down session + unregister all its agents."""
    if args.yes or input(f"kill session '{args.session}' and all agents? [y/N] ").lower() == "y":
        r = _req({"op": "agents"})
        for a in r.get("agents", []):
            if a.get("session") == args.session:
                _req({"op": "unregister", "name": a["name"]})
        tmux.kill_session(args.session)
        print(f"killed {args.session}")
    return 0


# ---------- parser ----------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agentmux",
        description="Linux-native multi-agent orchestration on tmux + Unix sockets.",
    )
    p.add_argument("--version", action="version", version=_version())
    sub = p.add_subparsers(dest="cmd", required=True)

    # daemon / lifecycle
    sp = sub.add_parser("daemon", help="Run broker daemon.")
    sp.add_argument("--detach", "-d", action="store_true", help="Daemonize.")
    sp.set_defaults(func=cmd_daemon)

    sp = sub.add_parser("stop", help="Stop running broker.")
    sp.set_defaults(func=cmd_stop)

    sp = sub.add_parser("status", help="Show context + broker health.")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("install", help="Install default config, hooks, examples.")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(func=cmd_install)

    sp = sub.add_parser("init", help="Write AGENTS.md in cwd (or --path).")
    sp.add_argument("--path")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(func=cmd_init)

    # agents
    sp = sub.add_parser("spawn", help="Create surface + launch agent CLI.")
    sp.add_argument("name", help="Agent name.")
    sp.add_argument("--session", default=config.DEFAULT_SESSION)
    sp.add_argument("--adapter", help=f"Adapter: {list_adapters()}")
    sp.add_argument("--role", help="planner|executor|reviewer|researcher|human")
    sp.add_argument("--run", help="Override launch command.")
    sp.set_defaults(func=cmd_spawn)

    sp = sub.add_parser("register", help="Register current/given pane as agent.")
    sp.add_argument("name")
    sp.add_argument("--surface")
    sp.add_argument("--role")
    sp.set_defaults(func=cmd_register)

    sp = sub.add_parser("unregister", help="Remove agent.")
    sp.add_argument("name")
    sp.set_defaults(func=cmd_unregister)

    sp = sub.add_parser("agents", help="List registered agents.")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_agents)

    # messaging
    sp = sub.add_parser("send", help="Send message to agent.")
    sp.add_argument("--from", dest="sender", required=True)
    sp.add_argument("--to", required=True)
    sp.add_argument("--kind", default="task",
                    choices=sorted(config.VALID_KINDS))
    sp.add_argument("--ref", help="Referenced message id.")
    sp.add_argument("--task", help="Task node id (for DAG).")
    sp.add_argument("--graph", help="Graph id.")
    sp.add_argument("--meta", help="JSON metadata.")
    sp.add_argument("body", help="Body, or '-' for stdin.")
    sp.set_defaults(func=cmd_send)

    sp = sub.add_parser("inbox", help="Fetch pending messages.")
    sp.add_argument("--agent")
    sp.add_argument("--peek", action="store_true", help="Don't consume.")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_inbox)

    sp = sub.add_parser("history", help="Show recent messages.")
    sp.add_argument("--agent", help="Filter by agent (sender or recipient).")
    sp.add_argument("--limit", type=int, default=50)
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_history)

    sp = sub.add_parser("capture", help="Capture a surface's screen buffer.")
    sp.add_argument("surface")
    sp.add_argument("--lines", type=int, default=200)
    sp.set_defaults(func=cmd_capture)

    # graph
    sp = sub.add_parser("graph", help="DAG task graph commands.")
    gsub = sp.add_subparsers(dest="graph_cmd", required=True)

    sp_run = gsub.add_parser("run", help="Launch a graph from YAML/JSON.")
    sp_run.add_argument("spec")
    sp_run.add_argument("--name")
    sp_run.add_argument("--wait", action="store_true")
    sp_run.add_argument("--timeout", type=int, default=1800)
    sp_run.set_defaults(func=cmd_graph_run)

    sp_st = gsub.add_parser("status", help="Show graph status.")
    sp_st.add_argument("graph")
    sp_st.add_argument("--json", action="store_true")
    sp_st.set_defaults(func=cmd_graph_status)

    sp_ls = gsub.add_parser("list", help="List graphs.")
    sp_ls.add_argument("--json", action="store_true")
    sp_ls.set_defaults(func=cmd_graph_list)

    sp_rn = gsub.add_parser("render", help="Render graph as DOT or ASCII.")
    sp_rn.add_argument("graph")
    sp_rn.add_argument("--format", choices=["dot", "ascii"], default="ascii")
    sp_rn.set_defaults(func=cmd_graph_render)

    # memory
    sp = sub.add_parser("memory", help="Shared memory store.")
    msub = sp.add_subparsers(dest="memory_cmd", required=True)

    sp_set = msub.add_parser("set", help="Set key.")
    sp_set.add_argument("scope")
    sp_set.add_argument("key")
    sp_set.add_argument("value", help="Value, or '-' for stdin.")
    sp_set.set_defaults(func=cmd_memory_set)

    sp_get = msub.add_parser("get", help="Get key.")
    sp_get.add_argument("scope")
    sp_get.add_argument("key")
    sp_get.add_argument("--raw", action="store_true", help="Print value only.")
    sp_get.set_defaults(func=cmd_memory_get)

    sp_ls = msub.add_parser("list", help="List entries.")
    sp_ls.add_argument("--scope")
    sp_ls.add_argument("--json", action="store_true")
    sp_ls.set_defaults(func=cmd_memory_list)

    sp_se = msub.add_parser("search", help="Search entries.")
    sp_se.add_argument("query")
    sp_se.add_argument("--scope")
    sp_se.add_argument("--json", action="store_true")
    sp_se.set_defaults(func=cmd_memory_search)

    # introspection
    sp = sub.add_parser("roles", help="List roles.")
    sp.set_defaults(func=cmd_roles)

    sp = sub.add_parser("adapters", help="List agent CLI adapters.")
    sp.set_defaults(func=cmd_adapters)

    sp = sub.add_parser("dashboard", help="Live TUI dashboard.")
    sp.set_defaults(func=cmd_dashboard)

    sp = sub.add_parser("attach", help="tmux attach to session.")
    sp.add_argument("--session", default=config.DEFAULT_SESSION)
    sp.set_defaults(func=cmd_attach)

    sp = sub.add_parser("kill", help="Kill session and unregister agents.")
    sp.add_argument("session")
    sp.add_argument("--yes", "-y", action="store_true")
    sp.set_defaults(func=cmd_kill)

    return p


def _version() -> str:
    from . import __version__
    return f"agentmux {__version__}"


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
