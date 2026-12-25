"""The mail sort in processes of their own, as many as the machine has cores to spare, so that it never holds the
server's interpreter.

Sorting a workspace's Inbox (mail._inbox: which conversations show, and why) is pure Python over tens of thousands of
messages: a second or two when little changed, 20 seconds and more when the rules did (a filter added, People changed),
on an old machine. In the server, every thread shares one interpreter (the GIL): while it sorted, every click waited.
Here it runs in worker processes, started with `spawn` (the same on macOS, Linux and Windows) at a lower priority.

How many: the cores this process may use (os.process_cpu_count, which follows the limits a system or a container
sets), less one for the server, and two at most (MOST). Each workspace always goes to the same worker (its place in the list, modulo that
number), which keeps its accounts and why each conversation shows in memory from one sort to the next; workspaces on
different workers sort at the same time, each on its own core. Measured on an 8-core machine of 2011 with 9 workspaces:
a full sort again (the rules changed) took 7.7 s instead of 14.7 s, for some 900 MB of memory across 7 workers instead
of 330 MB for one: the cores are what this machine lacks first. A worker starts at its workspace's first sort. On a
machine with two cores, one worker.

Off until the server starts it (`start`): a test, a script or a step sorts in its own process. A worker that breaks is
started again at its next sort; meanwhile, and when one cannot start at all, the sort runs where it is asked.
Standard library only.
"""
from __future__ import annotations

import multiprocessing
import os
import sys
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

NICE = 5  # how much lower than the server the workers run: when both want the processor, the pages go first

_state: dict = {"on": False, "workers": {}}
_guard = threading.Lock()  # guards _state; each worker has its own lock, so that two workspaces sort at once
_turns: dict[int, threading.Lock] = {}


MOST = 2  # workers at most: each holds its workspaces' mail in memory for good, ~100 MB and more


def cores() -> int:
    """How many workers at most: the cores this process may use, less one for the server, at least one, and never more
    than MOST. Seven workers on an 8-core server held some 750 MB between them, idle but for a few seconds now and
    then, and pushed the server into swap; two keep the sort out of the server's interpreter, which is what matters."""
    count = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    return max(1, min(MOST, count - 1))


def _settle() -> None:
    """In a worker, once: lower its priority, and watch the server it works for."""
    try:
        os.nice(NICE)
    except (OSError, AttributeError):  # Windows has no nice: it runs at the server's priority
        pass
    threading.Thread(target=_orphan, args=(os.getppid(),), daemon=True).start()


def _orphan(server: int, every: float = 5) -> None:
    """End the worker once its server is gone. A server killed outright (a crash, `kill -9`, an update that replaced it)
    leaves its workers behind, each still holding a share of the processor, for good: one ran 13 hours that way."""
    while True:
        time.sleep(every)
        if os.getppid() != server:
            os._exit(0)


def _slot(wid: str) -> int:
    """A workspace's worker: its place in the list, so that it always goes to the same one and finds its caches there."""
    from . import store
    ids = [w["id"] for w in store.workspaces()]
    return (ids.index(wid) if wid in ids else len(ids)) % cores()


def _worker(wid: str) -> tuple[int, ProcessPoolExecutor]:
    """The worker a workspace's sort goes to, started when first needed: always the same one for it."""
    with _guard:
        slot = _slot(wid)
        pool = _state["workers"].get(slot)
        if pool is None:
            pool = _state["workers"][slot] = ProcessPoolExecutor(
                max_workers=1, mp_context=multiprocessing.get_context("spawn"), initializer=_settle)
        _turns.setdefault(slot, threading.Lock())
        return slot, pool


def _drop(slot: int, wait: float = 0) -> None:
    with _guard:
        pool = _state["workers"].pop(slot, None)
    if pool:
        procs = list((getattr(pool, "_processes", None) or {}).values())
        for proc in procs:  # at once, even in the middle of a sort
            proc.terminate()
        for proc in procs if wait else []:  # waited for: a restart (execv) would never collect them, dead ones left for good
            proc.join(wait)
        pool.shutdown(wait=False, cancel_futures=True)


def start() -> None:
    """Sort in the workers from now on. Called by the server at its start; each worker starts at its first sort."""
    _state["on"] = True


def stop() -> None:
    """No more workers: each ended and waited for, and multiprocessing's helper that watched them too."""
    _state["on"] = False
    for slot in list(_state["workers"]):
        _drop(slot, wait=2)
    try:
        from multiprocessing import resource_tracker
        resource_tracker._resource_tracker._stop()  # private, but the only way: left alone it stays behind a restart
    except Exception:
        pass


def sort(wid: str, archived: bool = False) -> list[dict]:
    """A workspace's Inbox rows, sorted in its worker when they are on, else here (mail.sort). An error of the
    sort itself is raised as it would be in the server; a worker that cannot start or dies leaves the sort to be done here."""
    from . import mail
    if not _state["on"]:
        return mail.sort(wid, archived)
    try:
        slot, pool = _worker(wid)
    except Exception as exc:
        print(f"[mailsort] no worker ({exc!r}): sorting {wid} in the server", file=sys.stderr)
        return mail.sort(wid, archived)
    with _turns[slot]:  # one sort at a time per worker: another workspace that shares it waits its turn on the pipe
        try:
            job = pool.submit(mail.sort, wid, archived)
        except Exception as exc:  # it cannot start (an interpreter that cannot spawn a process)
            job, why = None, exc
        if job:
            try:
                return job.result()
            except (BrokenProcessPool, OSError, EOFError) as exc:  # it died: its next sort starts another
                why = exc
        print(f"[mailsort] worker {slot} stopped ({why!r}): sorting {wid} in the server", file=sys.stderr)
        _drop(slot)
    return mail.sort(wid, archived)
