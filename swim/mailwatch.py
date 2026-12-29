"""The mail watch: mail in Swim about a minute after it reaches the mailbox, not 15.

A fetch (mail.fetch) asks a mailbox several things at once and rewrites what Swim holds of the account. Doing that every
minute would load the server for nothing: most minutes, nothing came. So each account gets a cheap look instead, one
small call to its service that says whether anything changed (`changed(account, state) -> (bool, state)` on each class
of mailboxes.SERVICES; a service without one is not watched). Gmail answers from its history: what came, and what was
read, marked unread, archived or put back in the inbox there, since the last look. Outlook answers with its inbox's
counts. Only when mail came is the account fetched, from its last fetch (MARGIN before it, not an hour), and then what
follows a fetch follows (mailread.soon, h2h.soon, codes). What was only read or archived on the service is set on the
messages held, with no fetch; and nothing is written when it already shows so (Swim's own marks, echoed back).

How often: every FAST seconds while the owner is on Swim (the web app's screen ping, dashboard.py), every SLOW once they
have not been for AWAY seconds, and not at all after GONE: mail.routine's fetch every 15 minutes stays the fallback. An
account whose look fails (a refusal, Composio offline) waits twice as long each time, up to mail.SYNC. One look at a
time, one fetch at a time per account. The looks' state is kept in memory only: after a restart, the first look of
each account says yes once. Off under pytest. Standard library only.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from datetime import datetime, timedelta

from . import dashboard, mail, store
from .mailboxes import key

TICK = 15  # seconds between two passes over the accounts
FAST = 60  # seconds between two looks at an account while the owner is on Swim
SLOW = 300  # once they have been away AWAY seconds
AWAY = 600
GONE = 3600  # away this long: no look, mail.routine's fetch alone
MARGIN = timedelta(minutes=5)  # how far before its last fetch a watched fetch looks again

_STATE: dict[str, dict] = {}  # account -> {"svc": the service's state, "next": a monotonic time, "fails": a count}
_BUSY: set[str] = set()  # the accounts being looked at or fetched by the watch
_lock = threading.Lock()


def away(now: datetime | None = None) -> float:
    """Seconds since the owner was last on Swim's screen (any workspace), from today's and yesterday's screen files."""
    now = now or datetime.now().astimezone()
    for day in (now.date(), now.date() - timedelta(days=1)):
        minutes = [m for ms in (store.read_json(dashboard._screen(day), {}) or {}).values() for m in ms or []]
        if minutes:
            at = datetime.combine(day, datetime.min.time(), tzinfo=now.tzinfo) + timedelta(minutes=max(minutes) + 1)
            return max(0.0, (now - at).total_seconds())
    return float("inf")


def every(gone: float, fails: int = 0) -> float | None:
    """Seconds until an account's next look, by how long the owner has been away and how many looks failed in a row.
    None: no look."""
    if gone >= GONE:
        return None
    base = FAST if gone < AWAY else SLOW
    return min(base * 2 ** fails, mail.SYNC) if fails else base


def accounts() -> dict[str, str]:
    """The mailboxes to watch: those some workspace reads, held already (a first fetch is mail.routine's), whose
    service can say what changed."""
    out: dict[str, str] = {}
    for ws in store.workspaces():
        for acc, app in mail.boxes(ws).items():
            if app in mail.EMAIL and hasattr(mail.SERVICES[app], "changed") and mail._path(acc).exists():
                out[acc] = app
    return out


def apply(acc: str, moves: dict[str, dict]) -> int:
    """Set on the messages held what the service says was read, unread, archived or put back there. A message the
    owner changed here and the service has not confirmed (`owed`) keeps the owner's. Nothing is written when all shows
    so already. How many messages changed."""
    held = mail._account(acc)["messages"]
    todo: dict[str, dict] = {}
    for mid, fields in moves.items():
        m = held.get(key(acc, mid))
        if not m or m.get("owed"):
            continue
        diff = {f: v for f, v in fields.items() if bool(m.get(f)) != v}
        if diff:
            todo[m["key"]] = diff
    if todo:
        mail._change(acc, lambda d: [d["messages"][k].update(f) for k, f in todo.items() if k in d["messages"]])
    return len(todo)


def look(acc: str, app: str) -> str:
    """One look at an account, then what it calls for: "fetched" (mail came), "moved" (read or archived there),
    "same", or "failed". The fetch runs here: call it from a thread of its own."""
    svc, st = mail.SERVICES[app], _STATE.setdefault(acc, {"svc": {}, "next": 0.0, "fails": 0})
    try:
        came, new = svc.changed(acc, st["svc"])
        moves = new.pop("moves", {})
        moved = apply(acc, moves) if moves else 0
        if came:
            mail.fetch(acc, app, margin=MARGIN, reads=not getattr(svc, "MOVES", False))
        st.update(svc=new, fails=0)  # kept once the fetch went well: a failed one is looked for again
        return "fetched" if came else "moved" if moved else "same"
    except Exception as exc:  # a refusal, Composio offline, a fetch that broke: tried again later
        if not st["fails"]:
            print(f"[mailwatch] {acc}: the look failed, waiting longer: {exc}", file=sys.stderr)
        st["fails"] += 1
        return "failed"


def tick(mono: float | None = None, gone: float | None = None) -> list[str]:
    """One pass: each account whose look is due is looked at, in a thread of its own. The accounts started."""
    mono = time.monotonic() if mono is None else mono
    gone = away() if gone is None else gone
    started = []
    for acc, app in accounts().items():
        with _lock:
            st = _STATE.setdefault(acc, {"svc": {}, "next": 0.0, "fails": 0})
            if acc in _BUSY or acc in mail._FETCHING or mono < st["next"]:
                continue
            wait = every(gone, st["fails"])
            if wait is None:
                continue
            _BUSY.add(acc)

        def go(acc=acc, app=app, st=st):
            try:
                look(acc, app)
            finally:
                st["next"] = time.monotonic() + (every(gone, st["fails"]) or FAST)
                _BUSY.discard(acc)
        threading.Thread(target=go, daemon=True, name=f"mailwatch-{acc}").start()
        started.append(acc)
    return started


def routine(every_: int = TICK) -> threading.Event | None:
    """Every TICK seconds, the accounts due are looked at. Off under pytest. Set the event to stop."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return None
    stop = threading.Event()

    def watch() -> None:
        while not stop.wait(every_):
            try:
                tick()
            except Exception as exc:
                print(f"[mailwatch] the pass failed: {exc}", file=sys.stderr)

    threading.Thread(target=watch, daemon=True, name="mail-watch").start()
    return stop
