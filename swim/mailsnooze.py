"""Snooze: a conversation of the Inbox put away until a time, as in Gmail, kept by Swim and never written to the mailbox.

Kept per workspace in `runs/mail/snooze.json` (never committed): {conversation key: {until, last, at}}, `until` the
time it comes back (ISO with an offset), `last` the date of its last message when it was snoozed (a newer one brings it
back at once), `at` when. A file of its own rather than events of the calendar: a snooze is a mark on a row, read each
time the Inbox is read; an event would fire a turn, show in the Calendar and take a record per conversation.

Laid over the Inbox's rows (`laid`, from mail._made and mail._ready), never inside the sort: a snooze changes nothing
the sort reads. Kept while the rows are the same list, the file has the same stat and as many snoozes came due (a
count of dates, `stamp`): a page's refresh compares a few dates and makes nothing again, until one comes due.
Standard library only.
"""
from __future__ import annotations

import bisect
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from . import store

BACK = 3 * 24 * 3600  # seconds a conversation back from snooze stays at the top, marked, unless the owner opens it
lock = threading.RLock()


def _path(wid: str):
    return store.state_dir(wid) / "runs" / "mail" / "snooze.json"


def _ts(iso: str) -> float:
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    return (d if d.tzinfo else d.astimezone()).timestamp()


_HELD: dict[str, tuple] = {}  # the workspace -> (the file's stat, its entries, the times they come due, end)


def _held(wid: str) -> tuple:
    p = _path(wid)
    try:
        st = os.stat(p)
        stat = (st.st_mtime_ns, st.st_size)
    except OSError:
        stat = None
    hit = _HELD.get(wid)
    if hit and hit[0] == stat:
        return hit
    data = {}
    if stat:
        try:
            data = json.loads(p.read_text())
        except (OSError, ValueError):
            data = {}
    dues = sorted(_ts(e.get("until", "")) for e in data.values())
    _HELD[wid] = hit = (stat, data, dues, [d + BACK for d in dues])
    return hit


def entries(wid: str) -> dict:
    """The snoozes kept: shared, never change it."""
    return _held(wid)[1]


def stamp(wid: str, now: float | None = None) -> tuple:
    """What the overlay depends on: the file, and how many snoozes came due and how many ended (a bisect, no row read)."""
    stat, _, dues, ends = _held(wid)
    now = time.time() if now is None else now
    return stat, bisect.bisect_right(dues, now), bisect.bisect_right(ends, now)


def state(e: dict | None, r: dict, now: float) -> str:
    """Where a row stands: "" (no snooze, or it ended), "hidden" (snoozed), "time" (back, its time came), "message"
    (back, a message came)."""
    if not e:
        return ""
    due = _ts(e.get("until", ""))
    if now >= due + BACK:
        return ""
    if r["date"] > e.get("last", ""):
        return "message"
    return "hidden" if now < due else "time"


_LAID: dict[str, tuple] = {}  # the workspace -> (the rows it was laid on, the stamp, (shown, snoozed))


def lay(wid: str, rows: list[dict], now: float | None = None) -> tuple[list[dict], list[dict]]:
    """The rows as the lists show them, and the ones snoozed. A row back from snooze carries `snoozed` ({until, back})
    and goes first, the latest back first. Shared, never change them."""
    st = stamp(wid, now)
    hit = _LAID.get(wid)
    if hit and hit[0] is rows and hit[1] == st:
        return hit[2]
    now = time.time() if now is None else now
    es = entries(wid)
    if not es:
        out = (rows, [])
    else:
        top, shown, hidden = [], [], []
        for r in rows:
            e = es.get(r["key"])
            s = state(e, r, now)
            if not s:
                shown.append(r)
            elif s == "hidden":
                hidden.append({**r, "snoozed": {"until": e["until"], "back": ""}})
            else:
                (top if s == "time" else shown).append({**r, "snoozed": {"until": e["until"], "back": s}})
        top.sort(key=lambda r: _ts(r["snoozed"]["until"]), reverse=True)
        hidden.sort(key=lambda r: _ts(r["snoozed"]["until"]))
        out = (top + shown, hidden)
    _LAID[wid] = (rows, st, out)
    return out


def laid(wid: str, hit: tuple) -> tuple:
    """An Inbox's entry (mail._made: stamp, when, rows, unread in Primary) with the snoozed rows taken out."""
    shown = lay(wid, hit[2])[0]
    if shown is hit[2]:
        return hit
    key = (wid, "entry")
    kept = _LAID.get(key)
    if kept and kept[0] is shown and kept[1] is hit:
        return kept[2]
    new = (hit[0], hit[1], shown, sum(1 for r in shown if r["unread"] and r["panel"] == "primary"))
    _LAID[key] = (shown, hit, new)
    return new


def of(wid: str, ck: str) -> dict:
    """A conversation's snooze, for its page: {until} or {}."""
    e = entries(wid).get(ck)
    return {"until": e["until"]} if e and time.time() < _ts(e["until"]) + BACK else {}


# ------------------------------------------------------------------ the owner's changes (written once per call)

def _write(wid: str, change) -> None:
    with lock:
        data = dict(entries(wid))
        now = time.time()
        data = {k: e for k, e in data.items() if now < _ts(e.get("until", "")) + BACK}  # the ended ones go
        change(data)
        store.write_json(_path(wid), data)


def until(when: str) -> str:
    """The time asked for, as ISO with an offset; raises ValueError when it is not a time to come."""
    try:
        d = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"not a time: {when!r}") from None
    d = d if d.tzinfo else d.astimezone()
    if d <= datetime.now(timezone.utc) or d > datetime.now(timezone.utc) + timedelta(days=366):
        raise ValueError("snooze until a time to come, within a year")
    return d.isoformat(timespec="seconds")


def snooze(wid: str, rows: dict[str, dict], when: str) -> list[str]:
    """Snooze these conversations (key -> its row, for the date of its last message) until `when`."""
    at = until(when)

    def change(data):
        for ck, r in rows.items():
            data[ck] = {"until": at, "last": r["date"], "at": store.now()}
    _write(wid, change)
    return list(rows)


def seen(wid: str, ck: str, date: str) -> None:
    """The owner opened a conversation: a snooze that is back (its time came, or a message after it) is done."""
    e = entries(wid).get(ck)
    if e and (time.time() >= _ts(e.get("until", "")) or date > e.get("last", "")):
        clear(wid, [ck])


def clear(wid: str, keys, due_only: bool = False) -> None:
    """Take these conversations' snoozes off (Unsnooze, archived), or `due_only` the ones already back (opened, read).
    Writes nothing when there is nothing to take off: opening a conversation costs no write."""
    es, now = entries(wid), time.time()
    gone = [k for k in keys if k in es and (not due_only or now >= _ts(es[k].get("until", "")))]
    if gone:
        _write(wid, lambda data: [data.pop(k, None) for k in gone])
