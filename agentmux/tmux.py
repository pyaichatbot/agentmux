"""Thin tmux wrapper. Surfaces = panes, workspaces = sessions."""
from __future__ import annotations
import subprocess
import shutil
from dataclasses import dataclass
from typing import List, Optional, Dict


class TmuxError(RuntimeError):
    pass


def is_available() -> bool:
    return shutil.which("tmux") is not None


def _run(args: List[str], check: bool = True) -> str:
    if not is_available():
        raise TmuxError("tmux not installed. Install via apt/brew/pacman.")
    proc = subprocess.run(
        ["tmux", *args],
        capture_output=True,
        text=True,
    )
    if check and proc.returncode != 0:
        raise TmuxError(f"tmux {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


@dataclass
class Pane:
    session: str
    window_idx: int
    pane_idx: int
    title: str
    pid: int

    @property
    def target(self) -> str:
        return f"{self.session}:{self.window_idx}.{self.pane_idx}"

    @property
    def surface_id(self) -> str:
        return self.target


def list_sessions() -> List[str]:
    out = _run(["list-sessions", "-F", "#{session_name}"], check=False)
    return [line for line in out.splitlines() if line]


def session_exists(name: str) -> bool:
    return name in list_sessions()


def ensure_session(name: str) -> None:
    if session_exists(name):
        return
    _run(["new-session", "-d", "-s", name])


def list_panes(session: Optional[str] = None) -> List[Pane]:
    fmt = "#{session_name}\t#{window_index}\t#{pane_index}\t#{pane_title}\t#{pane_pid}"
    args = ["list-panes", "-a", "-F", fmt] if not session else ["list-panes", "-t", session, "-F", fmt]
    out = _run(args, check=False)
    panes: List[Pane] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 5:
            continue
        try:
            panes.append(Pane(
                session=parts[0],
                window_idx=int(parts[1]),
                pane_idx=int(parts[2]),
                title=parts[3],
                pid=int(parts[4]),
            ))
        except ValueError:
            continue
    return panes


def new_window(session: str, name: str, env: Optional[Dict[str, str]] = None) -> Pane:
    ensure_session(session)
    args = ["new-window", "-t", session, "-n", name, "-P", "-F",
            "#{session_name}\t#{window_index}\t#{pane_index}\t#{pane_title}\t#{pane_pid}"]
    if env:
        for k, v in env.items():
            args.extend(["-e", f"{k}={v}"])
    out = _run(args)
    parts = out.strip().split("\t")
    return Pane(
        session=parts[0],
        window_idx=int(parts[1]),
        pane_idx=int(parts[2]),
        title=parts[3],
        pid=int(parts[4]),
    )


def split_window(target: str, env: Optional[Dict[str, str]] = None, horizontal: bool = False) -> Pane:
    direction = "-h" if horizontal else "-v"
    args = ["split-window", direction, "-t", target, "-P", "-F",
            "#{session_name}\t#{window_index}\t#{pane_index}\t#{pane_title}\t#{pane_pid}"]
    if env:
        for k, v in env.items():
            args.extend(["-e", f"{k}={v}"])
    out = _run(args)
    parts = out.strip().split("\t")
    return Pane(
        session=parts[0],
        window_idx=int(parts[1]),
        pane_idx=int(parts[2]),
        title=parts[3],
        pid=int(parts[4]),
    )


def send_keys(target: str, text: str, enter: bool = True) -> None:
    # -l sends literal (no key name parsing)
    _run(["send-keys", "-t", target, "-l", text])
    if enter:
        _run(["send-keys", "-t", target, "Enter"])


def send_raw(target: str, text: str) -> None:
    """Send without Enter and without literal flag (for key sequences)."""
    _run(["send-keys", "-t", target, text])


def capture(target: str, lines: int = 200) -> str:
    out = _run(["capture-pane", "-t", target, "-p", "-S", f"-{lines}"])
    return out


def set_env(session: str, key: str, value: str) -> None:
    _run(["set-environment", "-t", session, key, value])


def kill_session(name: str) -> None:
    _run(["kill-session", "-t", name], check=False)


def pane_exists(target: str) -> bool:
    out = _run(["has-session", "-t", target.split(":")[0]], check=False)
    if "not found" in (out or "").lower():
        return False
    for p in list_panes():
        if p.target == target:
            return True
    return False


def current_pane_target() -> Optional[str]:
    """If running inside tmux, return current pane target."""
    import os
    if not os.environ.get("TMUX"):
        return None
    try:
        out = _run(["display-message", "-p",
                    "#{session_name}:#{window_index}.#{pane_index}"], check=False).strip()
        return out or None
    except TmuxError:
        return None
