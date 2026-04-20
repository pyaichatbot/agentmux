"""Broker daemon. Unix socket IPC, routing, timeouts, DAG dispatch."""
from __future__ import annotations
import json
import logging
import os
import socket
import socketserver
import threading
import time
from pathlib import Path
from typing import Dict, Any, Optional

from . import config, hooks, tmux
from .protocol import Message
from .store import Store
from .roles import check_permission
from . import graph as graph_mod

logger = logging.getLogger("agentmux.broker")
INTERNAL_SENDERS = {"agentmux-broker"}


class Broker:
    def __init__(self, store: Optional[Store] = None) -> None:
        config.ensure_dirs()
        self.store = store or Store()
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._watcher: Optional[threading.Thread] = None
        self._graph_runner: Optional[threading.Thread] = None

    # ---------- agent mgmt ----------
    def register(self, name: str, surface: str,
                 role: Optional[str] = None,
                 session: Optional[str] = None) -> None:
        self.store.register_agent(name, surface, role, session)
        hooks.fire("on_register", {"agent": name, "surface": surface, "role": role})
        logger.info("registered %s -> %s (role=%s)", name, surface, role)

    def unregister(self, name: str) -> None:
        self.store.unregister_agent(name)
        hooks.fire("on_unregister", {"agent": name})

    def list_agents(self) -> list[dict]:
        return self.store.list_agents()

    # ---------- messaging ----------
    def dispatch(self, msg: Message) -> Message:
        """Persist + deliver + hooks. Returns the message (possibly with deadline set)."""
        if msg.kind == "task" and not msg.deadline:
            msg.deadline = msg.ts + config.DEFAULT_TASK_TIMEOUT

        original_msg = None
        if msg.ref_id:
            original_msg = self.store.get_message(msg.ref_id)
            if not original_msg:
                raise ValueError(f"unknown ref: {msg.ref_id}")
            if not msg.task_id:
                msg.task_id = original_msg.get("task")
            if not msg.graph_id:
                msg.graph_id = original_msg.get("graph")

        # Role permission check
        sender_agent = self.store.get_agent(msg.sender)
        if not sender_agent and msg.sender not in INTERNAL_SENDERS:
            raise PermissionError(f"sender '{msg.sender}' is not registered")
        recipient_agent = self.store.get_agent(msg.recipient) or {}
        err = check_permission(
            sender_agent.get("role") if sender_agent else None,
            recipient_agent.get("role"),
            msg.kind,
        )
        if err:
            raise PermissionError(err)

        # Idempotency: if this ack/result already exists for same ref, skip.
        # (SQLite INSERT OR REPLACE handles dup ids; we also mark ref state.)
        self.store.save_message(msg.to_dict())

        # Track ack/completion on original task
        if msg.ref_id:
            if msg.kind == "ack":
                self.store.mark_acked(msg.ref_id)
            elif msg.kind in {"result", "error"}:
                self.store.mark_completed(msg.ref_id)
                if msg.task_id:
                    self._progress_task(msg)

        # Nudge recipient surface (non-fatal if tmux missing)
        recipient = self.store.get_agent(msg.recipient)
        if recipient and recipient.get("surface"):
            try:
                tmux.send_keys(
                    recipient["surface"],
                    f"# agentmux: {msg.kind} {msg.msg_id} from {msg.sender}",
                    enter=True,
                )
            except Exception as e:
                logger.debug("nudge failed: %s", e)

        hooks.fire(f"on_{msg.kind}", msg.to_dict())
        return msg

    def fetch_inbox(self, agent: str, peek: bool = False) -> list[dict]:
        self.store.touch_agent(agent)
        return self.store.peek_inbox(agent) if peek else self.store.pop_inbox(agent)

    # ---------- timeout watcher ----------
    def start_watcher(self) -> None:
        if self._watcher and self._watcher.is_alive():
            return
        self._watcher = threading.Thread(target=self._watch_loop, daemon=True)
        self._watcher.start()

    def _watch_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._check_timeouts()
            except Exception as e:
                logger.warning("watcher error: %s", e)
            self._stop.wait(5.0)

    def _check_timeouts(self) -> None:
        now = time.time()
        # Ack deadline
        ack_cutoff = now - config.DEFAULT_ACK_DEADLINE
        for m in self.store.pending_tasks_awaiting_ack(ack_cutoff):
            if m.get("completed"):
                continue
            # Fire timeout (once: mark acked=1 so we don't re-fire)
            self.store.mark_acked(m["id"])
            hooks.fire("on_timeout", {**m, "reason": "ack_deadline"})
            # Generate synthetic error message -> sender
            err_msg = Message(
                kind="error",
                sender="agentmux-broker",
                recipient=m["from"],
                body=f"task {m['id']} to '{m['to']}' received no ack within "
                     f"{config.DEFAULT_ACK_DEADLINE}s",
                ref_id=m["id"],
                task_id=m.get("task"),
                graph_id=m.get("graph"),
            )
            self.store.save_message(err_msg.to_dict())
            if m.get("task"):
                self._progress_task(err_msg)

    # ---------- graph orchestration ----------
    def start_graph_runner(self) -> None:
        if self._graph_runner and self._graph_runner.is_alive():
            return
        self._graph_runner = threading.Thread(target=self._graph_loop, daemon=True)
        self._graph_runner.start()

    def _graph_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._advance_graphs()
            except Exception as e:
                logger.warning("graph runner error: %s", e)
            self._stop.wait(3.0)

    def _advance_graphs(self) -> None:
        for g in self.store.list_graphs():
            if g["status"] != "running":
                continue
            ready = self.store.ready_tasks(g["id"])
            for t in ready:
                self._launch_task(g["id"], t)
            # Check completion
            tasks = self.store.get_tasks(g["id"])
            if tasks and all(t["status"] in {"done", "failed", "skipped"} for t in tasks):
                final = "done" if all(t["status"] == "done" for t in tasks) else "failed"
                self.store.update_graph_status(g["id"], final)
                hooks.fire("on_graph_done", {"graph": g["id"], "status": final})

    def _launch_task(self, graph_id: str, task: dict) -> None:
        msg = Message(
            kind="task",
            sender="planner",  # default orchestrator identity
            recipient=task["agent"],
            body=task["prompt"],
            task_id=task["id"],
            graph_id=graph_id,
            meta={"task_name": task["name"]},
        )
        try:
            self.dispatch(msg)
            self.store.set_task_status(task["id"], "running", msg_id=msg.msg_id)
        except Exception as e:
            self.store.set_task_status(task["id"], "failed", error=str(e))

    def _progress_task(self, msg: Message) -> None:
        """Update a task's status based on result/error message."""
        if not msg.task_id:
            return
        if msg.kind == "result":
            self.store.set_task_status(msg.task_id, "done", result=msg.body)
        elif msg.kind == "error":
            self.store.set_task_status(msg.task_id, "failed", error=msg.body)

    def launch_graph(self, spec: Dict[str, Any], name: Optional[str] = None) -> str:
        graph_id = graph_mod.materialize(self.store, spec, name=name)
        self.start_graph_runner()
        return graph_id

    # ---------- shutdown ----------
    def shutdown(self) -> None:
        self._stop.set()


# ---------- socket server ----------
class _Handler(socketserver.StreamRequestHandler):
    broker: Broker = None  # type: ignore

    def handle(self) -> None:
        try:
            raw = self.rfile.readline().decode("utf-8").strip()
            if not raw:
                return
            req = json.loads(raw)
            resp = self._dispatch(req)
        except Exception as e:
            resp = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        self.wfile.write((json.dumps(resp) + "\n").encode("utf-8"))

    def _dispatch(self, req: dict) -> dict:
        op = req.get("op")
        b = self.broker

        if op == "ping":
            return {"ok": True, "pong": time.time()}

        if op == "register":
            b.register(req["name"], req["surface"],
                       role=req.get("role"), session=req.get("session"))
            return {"ok": True}

        if op == "unregister":
            b.unregister(req["name"])
            return {"ok": True}

        if op == "agents":
            return {"ok": True, "agents": b.list_agents()}

        if op == "send":
            msg = Message(
                kind=req.get("kind", "task"),
                sender=req["from"],
                recipient=req["to"],
                body=req.get("body", ""),
                ref_id=req.get("ref"),
                task_id=req.get("task"),
                graph_id=req.get("graph"),
                meta=req.get("meta") or {},
            )
            msg.validate()
            b.dispatch(msg)
            return {"ok": True, "id": msg.msg_id, "deadline": msg.deadline}

        if op == "inbox":
            msgs = b.fetch_inbox(req["agent"], peek=req.get("peek", False))
            return {"ok": True, "messages": msgs}

        if op == "history":
            msgs = b.store.recent_messages(
                limit=req.get("limit", 100),
                agent=req.get("agent"),
            )
            return {"ok": True, "messages": msgs}

        if op == "memory_set":
            b.store.memory_set(req["scope"], req["key"], req["value"],
                               author=req.get("author"))
            return {"ok": True}
        if op == "memory_get":
            return {"ok": True, "entry": b.store.memory_get(req["scope"], req["key"])}
        if op == "memory_list":
            return {"ok": True, "entries": b.store.memory_list(req.get("scope"))}
        if op == "memory_search":
            return {"ok": True, "entries": b.store.memory_search(
                req["query"], req.get("scope"),
            )}

        if op == "graph_launch":
            gid = b.launch_graph(req["spec"], name=req.get("name"))
            return {"ok": True, "graph": gid}
        if op == "graph_status":
            g = b.store.get_graph(req["graph"])
            if not g:
                return {"ok": False, "error": "graph not found"}
            return {"ok": True, "graph": g, "tasks": b.store.get_tasks(req["graph"])}
        if op == "graph_list":
            return {"ok": True, "graphs": b.store.list_graphs()}

        return {"ok": False, "error": f"unknown op: {op}"}


class _UDSServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(socket_path: Optional[Path] = None) -> None:
    config.ensure_dirs()
    socket_path = socket_path or config.SOCKET_PATH
    if socket_path.exists():
        try:
            if client_request({"op": "ping"}, socket_path=socket_path, timeout=1.0).get("ok"):
                raise RuntimeError(f"broker already running on {socket_path}")
        except RuntimeError:
            raise
        except Exception:
            socket_path.unlink()

    broker = Broker()
    broker.start_watcher()
    broker.start_graph_runner()
    _Handler.broker = broker

    server = _UDSServer(str(socket_path), _Handler)
    os.chmod(socket_path, 0o600)
    # Write pid file
    config.PID_FILE.write_text(str(os.getpid()))
    logger.info("agentmux broker listening on %s (pid=%d)", socket_path, os.getpid())
    try:
        server.serve_forever()
    finally:
        broker.shutdown()
        if socket_path.exists():
            socket_path.unlink()
        if config.PID_FILE.exists():
            config.PID_FILE.unlink()


def client_request(req: dict,
                   socket_path: Optional[Path] = None,
                   timeout: float = 10.0) -> dict:
    socket_path = socket_path or config.SOCKET_PATH
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(str(socket_path))
        s.sendall((json.dumps(req) + "\n").encode("utf-8"))
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(8192)
            if not chunk:
                break
            buf += chunk
        if not buf:
            raise RuntimeError("empty response from broker")
        return json.loads(buf.decode("utf-8").strip())


def is_running(socket_path: Optional[Path] = None) -> bool:
    socket_path = socket_path or config.SOCKET_PATH
    if not socket_path.exists():
        return False
    try:
        r = client_request({"op": "ping"}, socket_path=socket_path, timeout=1.0)
        return bool(r.get("ok"))
    except Exception:
        return False
