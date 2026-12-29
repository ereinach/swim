"""The pulse: Swim says what changed, so the open pages need not ask every second.

Whoever changes what a page shows calls `changed` (store.write_json does, for every file Swim keeps). The page
listens on GET /api/events (routes/pulse.py), a stream of server-sent events, and refreshes when one comes
(web/pulse.js). Changes that come close together are sent as one. Standard library only."""
from __future__ import annotations

import asyncio
import threading

BEAT = 15.0  # seconds of silence before a line that only keeps the connection open
GATHER = 0.1  # seconds a change waits for the ones that follow it, sent together

_lock = threading.Lock()
_listeners: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
seq = 0  # how many changes were announced: an answer made since the last one may be given again (routes/workspaces.state)
_marks: dict[str, int] = {}  # a workspace ("" when it could not be said) -> seq at its last change
_rest = 0  # seq at the last change that was not a thread's
_rests: dict[str, int] = {}  # a workspace -> seq at its last change that was not a thread's


def changed(wid: str = "", thread: str = "") -> None:
    """Something a page shows changed: in this workspace ("" when it cannot be said), on this thread if on one.
    Called from any thread; costs nothing when no page listens."""
    global seq, _rest
    with _lock:
        seq += 1
        _marks[wid] = seq
        if not thread:
            _rest = _rests[wid] = seq
        listeners = list(_listeners)
    for loop, queue in listeners:
        try:
            loop.call_soon_threadsafe(queue.put_nowait, (wid, thread))
        except RuntimeError:
            pass  # its loop has closed: the server is stopping


def live(wid: str, thread: str, fields: dict) -> None:
    """What a running turn says as it goes (the reply being written, what the agent does: store.live), sent to the pages
    as it is, for them to change that one message. Not a change: no kept answer is made again for it, and no page reads
    anything again."""
    if not fields:
        return
    with _lock:
        listeners = list(_listeners)
    for loop, queue in listeners:
        try:
            loop.call_soon_threadsafe(queue.put_nowait, (wid, thread, fields))
        except RuntimeError:
            pass


def mark(wid: str) -> tuple[int, int, int]:
    """What a kept answer about one workspace is good until: it changes when something changed there, in Zero but its
    threads (Zero holds what every workspace reads: mail, people, settings; a thread of Zero's is Zero's alone), or
    somewhere that could not be said."""
    return _marks.get(wid, 0), _rests.get("zero", 0), _marks.get("", 0)


def own(wid: str) -> tuple[int, int]:
    """Narrower than `mark`: it changes only when something changed in this workspace itself, or somewhere that could
    not be said. For a kept answer made of that workspace's own files alone (its threads, its tasks: h2h.ready, the
    phone's rows), which Zero's mail and settings, written many times a minute, need not make again."""
    return _marks.get(wid, 0), _marks.get("", 0)


def zero() -> tuple[int, int]:
    """It changes when something changed in Zero but its threads (settings, accounts, agents, mail: what every workspace
    reads), or somewhere that could not be said (Swim's own folder). With the workspaces' own files (store.workspaces),
    what /api/state's settings part is made from: a task, a thread or an alert written in a project no longer makes it again."""
    return _rests.get("zero", 0), _marks.get("", 0)


def rest() -> int:
    """It changes when anything but a thread changed, anywhere: what no thread's turn touches (settings, access,
    agents) is kept until then."""
    return _rest


async def listen(beat: float = BEAT, gather: float = GATHER):
    """What changes, for one page, as long as it listens: {"ws": [workspace ids], "threads": [thread ids], "rest":
    [the workspaces where something other than a thread changed], "live": {thread: {"ws", and what it says now}} when a
    turn said something (pulse.live)} for each burst of changes, and None after `beat`
    seconds without any. A page showing a thread reads it again only when it is named, or its workspace is in `rest`."""
    queue: asyncio.Queue = asyncio.Queue()
    me = (asyncio.get_running_loop(), queue)
    with _lock:
        _listeners.append(me)
    try:
        while True:
            try:
                got = [await asyncio.wait_for(queue.get(), beat)]
            except asyncio.TimeoutError:
                yield None
                continue
            await asyncio.sleep(gather)
            while not queue.empty():
                got.append(queue.get_nowait())
            said: dict[str, dict] = {}  # thread -> what it says now (live), the last word of each field
            for x in got:
                if len(x) == 3:
                    said.setdefault(x[1], {"ws": x[0]}).update(x[2])
            got = [x for x in got if len(x) == 2]
            out = {"ws": sorted({w for w, _ in got}), "threads": sorted({t for _, t in got if t}),
                   "rest": sorted({w for w, t in got if not t})}
            if said:
                out["live"] = said
            yield out
    finally:
        with _lock:
            _listeners.remove(me)
