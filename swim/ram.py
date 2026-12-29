"""The queue: turns that wait for the machine's memory, or for its processor.

Each agent's turn is a process of its own, a few hundred megabytes and more once it builds or tests. On a small
server, many at once fill the memory: everything slows, then the kernel stops a process (health.py says which). So a
turn that would start while less than `floor` MB of memory is available, and another turn is at work, is queued
instead (`holds`, asked by `agent.start`; `tight` on the thread), and starts by itself once there is room (`wake`: at
the end of every turn, and every `EVERY` seconds). The owner's messages go first, then the oldest. A turn that
started is never stopped, and the queue never holds everything: with no turn at work, the next one starts whatever
the memory. "Start now" on the thread starts it anyway (`now` of `agent.start`). The line of automated turns
(waitline.py) is apart: it counts turns, this one reads memory, and a turn may wait for both.

A turn takes its memory over its first minute, so each one started in the last `SETTLE` seconds counts for `EACH` MB
not yet taken: ten turns asked for at once do not all see the same free memory.

The processor is the other limit: three test suites at once slow every page with memory to spare. So a turn is queued
the same way while the load (the one-minute average, `os.getloadavg`) is above `agent_load` % of the cores (150: a load
of 12 on 8 cores; 0: never), each turn that just started counting for one more.

Memory is read where the system says it plainly (Linux, /proc/meminfo's MemAvailable); elsewhere nothing is known
and nothing is queued. `agent_room` in Zero's preferences is the floor, 0 for no queue. Standard library only.
"""
from __future__ import annotations

import os
import sys
import threading
import time

from . import store

FLOOR = 1000  # MB of memory kept available before another turn starts, by default
EACH = 500  # MB a turn that just started is counted for, until it has taken its memory
SETTLE = 60  # seconds a turn takes to do so
BUSY = 150  # % of the cores: the load above which another turn waits, by default
EVERY = 20  # seconds between two looks at the queue
MEMINFO = "/proc/meminfo"
_recent: list[float] = []  # when the last turns started
_lock = threading.Lock()


def available() -> int | None:
    """The memory a new process could take without swapping, in MB, or None where the system does not say."""
    if "PYTEST_CURRENT_TEST" in os.environ:  # a test says what is free itself: the machine it runs on must not decide
        return None
    return read(MEMINFO)


def read(path: str) -> int | None:
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def floor() -> int:
    """The memory kept available, in MB, from Zero's preferences. 0: no queue."""
    from . import settings
    try:
        return max(0, int(settings.preferences().get("agent_room", FLOOR)))
    except (TypeError, ValueError):
        return FLOOR


def busy() -> int:
    """The load a turn waits above, in % of the cores, from Zero's preferences. 0: never."""
    from . import settings
    try:
        return max(0, int(settings.preferences().get("agent_load", BUSY)))
    except (TypeError, ValueError):
        return BUSY


def load() -> float | None:
    """The machine's load over the last minute, or None where the system does not say (Windows)."""
    if "PYTEST_CURRENT_TEST" in os.environ:  # as `available`: a test says it itself
        return None
    try:
        return os.getloadavg()[0]
    except (OSError, AttributeError):
        return None


def cores() -> int:
    return os.cpu_count() or 1


def working() -> int:
    """How many turns are at work, every workspace."""
    return sum(1 for ws in store.workspaces() for h in store.thread_heads(ws["id"], shared=True) if h.get("run"))


def _settling(now: float) -> int:
    with _lock:
        _recent[:] = [s for s in _recent if now - s < SETTLE]
        return len(_recent)


def started(now: float | None = None) -> None:
    """A turn starts: its memory is not taken yet."""
    with _lock:
        _recent.append(time.time() if now is None else now)


def holds(now: float | None = None) -> dict | None:
    """Why a turn waits now, or None when it may start: `{free, floor}` in MB (memory), or `{load, most, cores}`
    (the processor: the load, and the load it waits above)."""
    settling = _settling(time.time() if now is None else now)
    why = None
    keep = floor()
    free = available() if keep else None
    if free is not None and free - EACH * settling < keep:
        why = {"free": free, "floor": keep}
    pct = busy()
    at = load() if pct and not why else None
    if at is not None:
        most = round(cores() * pct / 100, 1)
        if at + settling > most:
            why = {"load": round(at, 1), "most": most, "cores": cores()}
    if not why or not working():  # never hold everything: with no turn at work, this one starts
        return None
    return why


def queue() -> list[dict]:
    """The turns that wait, in the order they start: the owner's messages first, then the oldest."""
    from . import budget
    out = []
    for ws in store.workspaces():
        for h in store.thread_heads(ws["id"], shared=True):
            if not h.get("tight") or h.get("archived") or h.get("run"):
                continue
            t = store.get_thread(ws["id"], h["id"])
            pending = [m for m in t["messages"] if m.get("pending")]
            if pending:
                out.append({"workspace": ws["id"], "thread": t["id"], "title": t["title"], "owner": budget.owners(pending),
                            **t["tight"]})
            else:  # nothing left to answer (the owner took the message back): it waits for nothing
                store.update_thread(ws["id"], t["id"], tight=None)
    return sorted(out, key=lambda q: (not q["owner"], q.get("since") or ""))


def wake(port: int) -> list[tuple[str, str]]:
    """Start the queued turns there is room for now, in order. `agent.start` asks `holds` again for each."""
    from . import agent
    out = []
    for q in queue():
        if holds():
            break
        t = agent.start(q["workspace"], q["thread"], port)
        if agent.running(t):
            out.append((q["workspace"], q["thread"]))
    return out


def wake_soon(port: int) -> None:
    """`wake` in the background, at the end of a turn: its memory is free again."""
    def run():
        try:
            wake(port)
        except Exception as exc:  # the routine looks again
            print(f"The queue was not looked at: {exc}", file=sys.stderr)
    threading.Thread(target=run, daemon=True, name="queue-wake").start()


def routine(port: int, every: int = EVERY) -> threading.Event:
    """Look at the queue every few seconds. Set the event to stop."""
    stop = threading.Event()

    def run() -> None:
        while not stop.wait(every):
            try:
                wake(port)
            except Exception as exc:  # tried again at the next pass
                print(f"The queue was not looked at: {exc}", file=sys.stderr)

    threading.Thread(target=run, daemon=True, name="queue").start()
    return stop
