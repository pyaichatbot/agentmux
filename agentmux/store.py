"""SQLite-backed durable storage. Messages, tasks, graphs, memory."""
from __future__ import annotations
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

from . import config as _config


class Store:
    """Thread-safe SQLite wrapper. One connection per thread."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (_config.STATE_DIR / "agentmux.db")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._local = threading.local()
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "c"):
            c = sqlite3.connect(str(self.path), isolation_level=None, check_same_thread=False)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA foreign_keys=ON")
            c.row_factory = sqlite3.Row
            self._local.c = c
        return self._local.c

    def _init_schema(self) -> None:
        c = self._conn()
        c.executescript("""
        CREATE TABLE IF NOT EXISTS agents (
            name      TEXT PRIMARY KEY,
            surface   TEXT NOT NULL,
            role      TEXT,
            session   TEXT,
            registered_at REAL NOT NULL,
            last_seen REAL
        );

        CREATE TABLE IF NOT EXISTS messages (
            id         TEXT PRIMARY KEY,
            kind       TEXT NOT NULL,
            sender     TEXT NOT NULL,
            recipient  TEXT NOT NULL,
            body       TEXT,
            ref_id     TEXT,
            task_id    TEXT,
            graph_id   TEXT,
            ts         REAL NOT NULL,
            deadline   REAL,
            meta       TEXT,
            delivered  INTEGER DEFAULT 0,
            consumed   INTEGER DEFAULT 0,
            acked      INTEGER DEFAULT 0,
            completed  INTEGER DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_msg_recipient ON messages(recipient, consumed);
        CREATE INDEX IF NOT EXISTS idx_msg_ref ON messages(ref_id);
        CREATE INDEX IF NOT EXISTS idx_msg_task ON messages(task_id);

        CREATE TABLE IF NOT EXISTS graphs (
            id         TEXT PRIMARY KEY,
            name       TEXT,
            created_at REAL NOT NULL,
            status     TEXT DEFAULT 'running',
            spec       TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id         TEXT PRIMARY KEY,
            graph_id   TEXT NOT NULL,
            name       TEXT NOT NULL,
            agent      TEXT NOT NULL,
            prompt     TEXT NOT NULL,
            deps       TEXT,
            status     TEXT DEFAULT 'pending',
            msg_id     TEXT,
            result     TEXT,
            error      TEXT,
            started_at REAL,
            ended_at   REAL,
            FOREIGN KEY(graph_id) REFERENCES graphs(id)
        );
        CREATE INDEX IF NOT EXISTS idx_task_graph ON tasks(graph_id);
        CREATE INDEX IF NOT EXISTS idx_task_status ON tasks(status);

        CREATE TABLE IF NOT EXISTS memory (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            scope      TEXT NOT NULL,
            key        TEXT NOT NULL,
            value      TEXT NOT NULL,
            author     TEXT,
            ts         REAL NOT NULL,
            UNIQUE(scope, key)
        );
        CREATE INDEX IF NOT EXISTS idx_memory_scope ON memory(scope);
        """)

    # ----- agents -----
    def register_agent(self, name: str, surface: str, role: Optional[str] = None,
                       session: Optional[str] = None) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT INTO agents(name, surface, role, session, registered_at, last_seen) "
                "VALUES(?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET surface=excluded.surface, "
                "role=COALESCE(excluded.role, agents.role), session=excluded.session, "
                "last_seen=excluded.last_seen",
                (name, surface, role, session, time.time(), time.time()),
            )

    def unregister_agent(self, name: str) -> None:
        with self._lock:
            self._conn().execute("DELETE FROM agents WHERE name=?", (name,))

    def get_agent(self, name: str) -> Optional[Dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM agents WHERE name=?", (name,)).fetchone()
        return dict(row) if row else None

    def list_agents(self) -> List[Dict[str, Any]]:
        rows = self._conn().execute("SELECT * FROM agents ORDER BY name").fetchall()
        return [dict(r) for r in rows]

    def touch_agent(self, name: str) -> None:
        with self._lock:
            self._conn().execute("UPDATE agents SET last_seen=? WHERE name=?",
                                 (time.time(), name))

    # ----- messages -----
    def save_message(self, msg: Dict[str, Any]) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT OR REPLACE INTO messages(id, kind, sender, recipient, body, ref_id, "
                "task_id, graph_id, ts, deadline, meta, delivered) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                (msg["id"], msg["kind"], msg["from"], msg["to"], msg.get("body", ""),
                 msg.get("ref"), msg.get("task"), msg.get("graph"), msg["ts"],
                 msg.get("deadline"), json.dumps(msg.get("meta") or {}))
            )

    def pop_inbox(self, agent: str, limit: int = 100) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn().execute(
                "SELECT * FROM messages WHERE recipient=? AND consumed=0 "
                "ORDER BY ts ASC LIMIT ?", (agent, limit),
            ).fetchall()
            ids = [r["id"] for r in rows]
            if ids:
                placeholders = ",".join("?" for _ in ids)
                self._conn().execute(
                    f"UPDATE messages SET consumed=1 WHERE id IN ({placeholders})", ids,
                )
            return [self._row_to_msg(r) for r in rows]

    def peek_inbox(self, agent: str, limit: int = 100) -> List[Dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM messages WHERE recipient=? AND consumed=0 "
            "ORDER BY ts ASC LIMIT ?", (agent, limit),
        ).fetchall()
        return [self._row_to_msg(r) for r in rows]

    def get_message(self, msg_id: str) -> Optional[Dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM messages WHERE id=?", (msg_id,)).fetchone()
        return self._row_to_msg(row) if row else None

    def mark_acked(self, ref_id: str) -> None:
        with self._lock:
            self._conn().execute("UPDATE messages SET acked=1 WHERE id=?", (ref_id,))

    def mark_completed(self, ref_id: str) -> None:
        with self._lock:
            self._conn().execute(
                "UPDATE messages SET completed=1, acked=1 WHERE id=?", (ref_id,),
            )

    def pending_tasks_awaiting_ack(self, deadline_ts: float) -> List[Dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM messages WHERE kind='task' AND acked=0 AND ts<?",
            (deadline_ts,),
        ).fetchall()
        return [self._row_to_msg(r) for r in rows]

    def recent_messages(self, limit: int = 100, agent: Optional[str] = None) -> List[Dict[str, Any]]:
        if agent:
            rows = self._conn().execute(
                "SELECT * FROM messages WHERE sender=? OR recipient=? "
                "ORDER BY ts DESC LIMIT ?", (agent, agent, limit),
            ).fetchall()
        else:
            rows = self._conn().execute(
                "SELECT * FROM messages ORDER BY ts DESC LIMIT ?", (limit,),
            ).fetchall()
        return [self._row_to_msg(r) for r in rows]

    def _row_to_msg(self, r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": r["id"], "kind": r["kind"], "from": r["sender"], "to": r["recipient"],
            "body": r["body"], "ref": r["ref_id"], "task": r["task_id"],
            "graph": r["graph_id"], "ts": r["ts"], "deadline": r["deadline"],
            "meta": json.loads(r["meta"] or "{}"),
            "acked": bool(r["acked"]), "completed": bool(r["completed"]),
        }

    # ----- graphs / tasks -----
    def create_graph(self, graph_id: str, name: str, spec: Dict[str, Any]) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT INTO graphs(id, name, created_at, spec) VALUES(?, ?, ?, ?)",
                (graph_id, name, time.time(), json.dumps(spec)),
            )

    def update_graph_status(self, graph_id: str, status: str) -> None:
        with self._lock:
            self._conn().execute("UPDATE graphs SET status=? WHERE id=?",
                                 (status, graph_id))

    def get_graph(self, graph_id: str) -> Optional[Dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM graphs WHERE id=?", (graph_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["spec"] = json.loads(d["spec"])
        return d

    def list_graphs(self) -> List[Dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT id, name, created_at, status FROM graphs ORDER BY created_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def add_task(self, task_id: str, graph_id: str, name: str, agent: str,
                 prompt: str, deps: List[str]) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT INTO tasks(id, graph_id, name, agent, prompt, deps) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (task_id, graph_id, name, agent, prompt, json.dumps(deps)),
            )

    def set_task_status(self, task_id: str, status: str,
                        msg_id: Optional[str] = None,
                        result: Optional[str] = None,
                        error: Optional[str] = None) -> None:
        with self._lock:
            now = time.time()
            fields = ["status=?"]
            values: List[Any] = [status]
            if msg_id is not None:
                fields.append("msg_id=?")
                values.append(msg_id)
            if result is not None:
                fields.append("result=?")
                values.append(result)
            if error is not None:
                fields.append("error=?")
                values.append(error)
            if status == "running":
                fields.append("started_at=?")
                values.append(now)
            if status in {"done", "failed", "skipped"}:
                fields.append("ended_at=?")
                values.append(now)
            values.append(task_id)
            self._conn().execute(
                f"UPDATE tasks SET {', '.join(fields)} WHERE id=?", values,
            )

    def get_task_by_msg(self, msg_id: str) -> Optional[Dict[str, Any]]:
        row = self._conn().execute("SELECT * FROM tasks WHERE msg_id=?", (msg_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["deps"] = json.loads(d["deps"] or "[]")
        return d

    def get_tasks(self, graph_id: str) -> List[Dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM tasks WHERE graph_id=? ORDER BY id", (graph_id,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["deps"] = json.loads(d["deps"] or "[]")
            out.append(d)
        return out

    def ready_tasks(self, graph_id: str) -> List[Dict[str, Any]]:
        """Pending tasks whose deps are all done."""
        tasks = self.get_tasks(graph_id)
        status_by_id = {t["id"]: t["status"] for t in tasks}
        ready = []
        for t in tasks:
            if t["status"] != "pending":
                continue
            if all(status_by_id.get(d) == "done" for d in t["deps"]):
                ready.append(t)
        return ready

    # ----- memory -----
    def memory_set(self, scope: str, key: str, value: str, author: Optional[str] = None) -> None:
        with self._lock:
            self._conn().execute(
                "INSERT INTO memory(scope, key, value, author, ts) VALUES(?, ?, ?, ?, ?) "
                "ON CONFLICT(scope, key) DO UPDATE SET value=excluded.value, "
                "author=excluded.author, ts=excluded.ts",
                (scope, key, value, author, time.time()),
            )

    def memory_get(self, scope: str, key: str) -> Optional[Dict[str, Any]]:
        row = self._conn().execute(
            "SELECT * FROM memory WHERE scope=? AND key=?", (scope, key),
        ).fetchone()
        return dict(row) if row else None

    def memory_list(self, scope: Optional[str] = None) -> List[Dict[str, Any]]:
        if scope:
            rows = self._conn().execute(
                "SELECT * FROM memory WHERE scope=? ORDER BY ts DESC", (scope,),
            ).fetchall()
        else:
            rows = self._conn().execute(
                "SELECT * FROM memory ORDER BY ts DESC",
            ).fetchall()
        return [dict(r) for r in rows]

    def memory_search(self, query: str, scope: Optional[str] = None) -> List[Dict[str, Any]]:
        q = f"%{query}%"
        if scope:
            rows = self._conn().execute(
                "SELECT * FROM memory WHERE scope=? AND (key LIKE ? OR value LIKE ?) "
                "ORDER BY ts DESC", (scope, q, q),
            ).fetchall()
        else:
            rows = self._conn().execute(
                "SELECT * FROM memory WHERE key LIKE ? OR value LIKE ? ORDER BY ts DESC",
                (q, q),
            ).fetchall()
        return [dict(r) for r in rows]
