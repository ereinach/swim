"""The line: automated turns take turns, so that the calendar never starts more agents than the machine can hold.

A turn is automated when nothing but Swim asked for it: the calendar, a habit, Noctambulist, H2H, an agent carrying on
by itself (onward.py) (`automated`). At most
`auto_at_once` of them run at a time, over every workspace (Zero's preference, 1 by default, 0 for no limit). The others
wait with `queued` on their thread and start by themselves, first come first served (`wake`, at each look of the clock).
What the owner sends never waits and is not counted, and a message of theirs in a thread that waits starts it.

A turn that wrote nothing for `SILENT` seconds (stuck, or waiting for an approval) gives its place away: one turn that
hangs never holds the line for good. No model, standard library only.
"""
from __future__ import annotations

import os
import sys
import time

from . import store

AT_ONCE = 1
SILENT = 1800  # seconds without a word in its log before a running turn no longer holds its place


def at_once() -> int:
    """How many automated turns may run at a time, 0 for no limit, from Zero's preferences."""
    from . import settings
    try:
        return max(0, int(settings.preferences().get("auto_at_once", AT_ONCE)))
    except (TypeError, ValueError):
        return AT_ONCE


def _by_itself(m: dict) -> bool:
    who = m.get("who") or ""
    return (who in ("Calendar", "H2H") or who.split(":")[0] == "Habit"
            or (who == "Swim" and (m.get("text") or "").startswith("Noctambulist:"))
            or bool(m.get("onward")))  # a turn an agent takes by itself (onward.py)


def automated(pending: list[dict]) -> bool:
    """Whether every message a turn would answer was written by Swim's own clockwork."""
    return bool(pending) and all(_by_itself(m) for m in pending)


def _holds_a_place(t: dict) -> bool:
    run = t.get("run")
    if not run or not run.get("auto"):
        return False
    try:
        return time.time() - os.path.getmtime(run["log"]) < SILENT
    except (OSError, KeyError):
        return True  # its log cannot be read: counted, as any turn that runs


def _heads():
    for ws in store.workspaces():
        for t in store.thread_heads(ws["id"], shared=True):
            yield ws["id"], t


def waiting() -> list[tuple[str, str]]:
    """The threads in line, the one that waited longest first."""
    found = [(t["queued"], wid, t["id"]) for wid, t in _heads() 
             if t.get("queued") and not any(t.get(k) for k in ("run", "archived", "later", "carrying", "reserve"))]
    return [(wid, tid) for _, wid, tid in sorted(found)]


def full() -> bool:
    """Whether every place is taken."""
    most = at_once()
    return bool(most) and sum(_holds_a_place(t) for _, t in _heads()) >= most


def holds(wid: str, t: dict, pending: list[dict]) -> bool:
    """Whether a turn must wait: automated, and no place is free or another thread came before it."""
    if not automated(pending) or not at_once():
        return False
    first = next(iter(waiting()), None)
    return full() or (first is not None and first != (wid, t["id"]))


def wake(port: int) -> list[tuple[str, str]]:
    """Start the threads in line while there are places. The ones it started."""
    from . import agent
    started = []
    for wid, tid in waiting():
        if full():
            break
        try:
            if agent.start(wid, tid, port).get("run"):
                started.append((wid, tid))
        except Exception as exc:  # one that cannot start leaves the line: it keeps no other waiting
            print(f"{tid} of {wid} left the line, it could not start: {exc}", file=sys.stderr)
            store.update_thread(wid, tid, queued=None)
    return started
