"""Live TUI dashboard. Curses-based. Shows agents, messages, graphs."""
from __future__ import annotations
import curses
import time
from typing import List

from . import broker as broker_mod


class Dashboard:
    def __init__(self) -> None:
        self.selected_agent: str = ""
        self.tab = 0  # 0=agents, 1=messages, 2=graphs

    def run(self, stdscr) -> None:
        curses.curs_set(0)
        stdscr.nodelay(True)
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_YELLOW, -1)
        curses.init_pair(3, curses.COLOR_GREEN, -1)
        curses.init_pair(4, curses.COLOR_RED, -1)
        curses.init_pair(5, curses.COLOR_MAGENTA, -1)

        while True:
            stdscr.erase()
            h, w = stdscr.getmaxyx()
            self._draw_header(stdscr, w)
            if self.tab == 0:
                self._draw_agents(stdscr, h, w)
            elif self.tab == 1:
                self._draw_messages(stdscr, h, w)
            else:
                self._draw_graphs(stdscr, h, w)
            self._draw_footer(stdscr, h, w)
            stdscr.refresh()

            # Input
            try:
                ch = stdscr.getch()
            except Exception:
                ch = -1
            if ch == ord("q"):
                return
            if ch == ord("1"):
                self.tab = 0
            elif ch == ord("2"):
                self.tab = 1
            elif ch == ord("3"):
                self.tab = 2
            elif ch == ord("r"):
                pass  # force redraw
            time.sleep(0.8)

    # ---------- renderers ----------
    def _draw_header(self, stdscr, w: int) -> None:
        title = " agentmux dashboard "
        stdscr.addstr(0, 0, title + "=" * (w - len(title) - 1), curses.color_pair(5))
        tabs = [" [1] Agents ", " [2] Messages ", " [3] Graphs "]
        x = 0
        for i, t in enumerate(tabs):
            attr = curses.A_REVERSE if i == self.tab else curses.A_NORMAL
            stdscr.addstr(1, x, t, attr)
            x += len(t) + 1

    def _draw_footer(self, stdscr, h: int, w: int) -> None:
        try:
            running = broker_mod.is_running()
        except Exception:
            running = False
        status = "broker: UP" if running else "broker: DOWN"
        attr = curses.color_pair(3) if running else curses.color_pair(4)
        msg = f"  {status}   [q]uit  [1/2/3] tab   refresh: 0.8s"
        stdscr.addstr(h - 1, 0, msg[: w - 1], attr)

    def _draw_agents(self, stdscr, h: int, w: int) -> None:
        try:
            resp = broker_mod.client_request({"op": "agents"}, timeout=1.0)
            agents = resp.get("agents", [])
        except Exception as e:
            stdscr.addstr(3, 2, f"broker unreachable: {e}", curses.color_pair(4))
            return
        header = f"{'NAME':<16} {'ROLE':<12} {'SURFACE':<22} {'LAST SEEN'}"
        stdscr.addstr(3, 2, header, curses.A_BOLD)
        for i, a in enumerate(agents):
            y = 5 + i
            if y >= h - 2:
                break
            last = a.get("last_seen")
            last_s = f"{time.time() - last:.1f}s ago" if last else "-"
            line = f"{a['name']:<16} {(a.get('role') or '-'):<12} {a['surface']:<22} {last_s}"
            stdscr.addstr(y, 2, line[: w - 3])

    def _draw_messages(self, stdscr, h: int, w: int) -> None:
        try:
            resp = broker_mod.client_request({"op": "history", "limit": h - 6}, timeout=1.0)
            msgs = resp.get("messages", [])
        except Exception as e:
            stdscr.addstr(3, 2, f"broker unreachable: {e}", curses.color_pair(4))
            return
        header = f"{'TIME':<8} {'KIND':<7} {'FROM':<12} {'TO':<12} BODY"
        stdscr.addstr(3, 2, header, curses.A_BOLD)
        for i, m in enumerate(msgs):
            y = 5 + i
            if y >= h - 2:
                break
            t = time.strftime("%H:%M:%S", time.localtime(m["ts"]))
            body = (m.get("body") or "").replace("\n", " ")[: w - 45]
            attr = curses.A_NORMAL
            color = {"task": 1, "ack": 2, "result": 3, "error": 4}.get(m["kind"])
            if color:
                attr = curses.color_pair(color)
            line = f"{t:<8} {m['kind']:<7} {m['from']:<12} {m['to']:<12} {body}"
            stdscr.addstr(y, 2, line[: w - 3], attr)

    def _draw_graphs(self, stdscr, h: int, w: int) -> None:
        try:
            resp = broker_mod.client_request({"op": "graph_list"}, timeout=1.0)
            graphs = resp.get("graphs", [])
        except Exception as e:
            stdscr.addstr(3, 2, f"broker unreachable: {e}", curses.color_pair(4))
            return
        header = f"{'GRAPH ID':<14} {'NAME':<24} {'STATUS':<10} {'CREATED'}"
        stdscr.addstr(3, 2, header, curses.A_BOLD)
        for i, g in enumerate(graphs):
            y = 5 + i
            if y >= h - 2:
                break
            t = time.strftime("%Y-%m-%d %H:%M", time.localtime(g["created_at"]))
            color = {"running": 2, "done": 3, "failed": 4}.get(g["status"], 0)
            attr = curses.color_pair(color) if color else curses.A_NORMAL
            line = f"{g['id']:<14} {g['name'][:23]:<24} {g['status']:<10} {t}"
            stdscr.addstr(y, 2, line[: w - 3], attr)


def launch() -> None:
    dash = Dashboard()
    curses.wrapper(dash.run)
