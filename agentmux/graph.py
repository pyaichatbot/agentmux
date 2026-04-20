"""DAG task graph. YAML/JSON spec -> executed via broker messages."""
from __future__ import annotations
import json
import uuid
from pathlib import Path
from typing import Dict, Any, List, Optional


def load_graph_spec(path: Path) -> Dict[str, Any]:
    """Load a graph spec from YAML or JSON."""
    text = Path(path).read_text()
    suffix = Path(path).suffix.lower()
    if suffix in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore
            return yaml.safe_load(text)
        except ImportError:
            raise RuntimeError("YAML spec requires: pip install pyyaml")
    return json.loads(text)


def validate_spec(spec: Dict[str, Any]) -> None:
    """Validate DAG spec. Raises ValueError on issues."""
    if "tasks" not in spec or not isinstance(spec["tasks"], list):
        raise ValueError("spec must contain a 'tasks' list")
    names = set()
    for t in spec["tasks"]:
        for field in ("name", "agent", "prompt"):
            if field not in t:
                raise ValueError(f"task missing required field '{field}': {t}")
        if t["name"] in names:
            raise ValueError(f"duplicate task name: {t['name']}")
        names.add(t["name"])
    # Check deps reference existing tasks
    for t in spec["tasks"]:
        for dep in t.get("deps", []) or []:
            if dep not in names:
                raise ValueError(f"task '{t['name']}' depends on unknown task '{dep}'")
    # Check for cycles
    _detect_cycles(spec["tasks"])


def _detect_cycles(tasks: List[Dict[str, Any]]) -> None:
    deps: Dict[str, List[str]] = {t["name"]: list(t.get("deps", []) or []) for t in tasks}
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {n: WHITE for n in deps}

    def visit(n: str, stack: List[str]) -> None:
        if color[n] == GRAY:
            raise ValueError(f"cycle detected: {' -> '.join(stack + [n])}")
        if color[n] == BLACK:
            return
        color[n] = GRAY
        for d in deps[n]:
            visit(d, stack + [n])
        color[n] = BLACK

    for n in deps:
        visit(n, [])


def materialize(store, spec: Dict[str, Any], name: Optional[str] = None) -> str:
    """Persist a graph spec + its tasks. Return graph_id."""
    validate_spec(spec)
    graph_id = uuid.uuid4().hex[:12]
    store.create_graph(graph_id, name or spec.get("name", "graph"), spec)
    name_to_id: Dict[str, str] = {}
    # First pass: allocate task ids
    for t in spec["tasks"]:
        name_to_id[t["name"]] = uuid.uuid4().hex[:12]
    # Second pass: persist with deps resolved to ids
    for t in spec["tasks"]:
        dep_ids = [name_to_id[d] for d in (t.get("deps") or [])]
        store.add_task(
            task_id=name_to_id[t["name"]],
            graph_id=graph_id,
            name=t["name"],
            agent=t["agent"],
            prompt=t["prompt"],
            deps=dep_ids,
        )
    return graph_id


def render_dot(store, graph_id: str) -> str:
    """Render a graph as Graphviz DOT."""
    tasks = store.get_tasks(graph_id)
    id_to_name = {t["id"]: t["name"] for t in tasks}
    lines = [f'digraph "{graph_id}" {{', '  rankdir=LR;', '  node [shape=box, style=rounded];']
    status_color = {
        "pending": "gray", "running": "yellow", "done": "green",
        "failed": "red", "skipped": "orange",
    }
    for t in tasks:
        color = status_color.get(t["status"], "white")
        label = f'{t["name"]}\\n[{t["agent"]}]\\n{t["status"]}'
        lines.append(f'  "{t["name"]}" [label="{label}", fillcolor={color}, style="rounded,filled"];')
    for t in tasks:
        for dep_id in t["deps"]:
            dep_name = id_to_name.get(dep_id, dep_id)
            lines.append(f'  "{dep_name}" -> "{t["name"]}";')
    lines.append("}")
    return "\n".join(lines)


def render_ascii(store, graph_id: str) -> str:
    """Simple ASCII status table."""
    tasks = store.get_tasks(graph_id)
    id_to_name = {t["id"]: t["name"] for t in tasks}
    lines = [f"Graph: {graph_id}", "-" * 70]
    lines.append(f"{'STATUS':<10} {'TASK':<20} {'AGENT':<12} {'DEPS'}")
    lines.append("-" * 70)
    for t in tasks:
        dep_names = ",".join(id_to_name.get(d, d[:6]) for d in t["deps"]) or "-"
        lines.append(f"{t['status']:<10} {t['name']:<20} {t['agent']:<12} {dep_names}")
    return "\n".join(lines)
