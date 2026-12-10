"""The dashboard, a tab of every workspace: how much time went into each workspace over a period, and what each
one holds. Zero's shows every workspace; another workspace's shows only itself.

Two times. The owner's screen time: the web app says, once a minute, which workspace is on screen while the owner
is there (the window has the focus and was used in the last two minutes), and `seen` keeps the minute, once
however many windows are open, in Zero's `.swim/screen/<day>.json`, out of git.
And the agents' working time, read back from the threads: a reply took from the moment its run started
(`started` on the message) to the moment it was written. Replies written before runs were dated count from
the message they answer, capped, so a message left waiting does not count as hours of work. A run still
going counts up to now. The period is cut into cells, the dashboard's grid, each holding the seconds worked in it.
Standard library only.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

from . import agents, people, records, store

CAP = timedelta(hours=3)  # the longest a reply with no start of its own is counted
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
# [key, label, days back from today, cells, length of a cell]: cells of a whole length, ending at midnight tonight
RANGES = [
    ("today", "Today", 0, 24, HOUR),
    ("yesterday", "Yesterday", 1, 24, HOUR),
    ("3d", "Last 3 days", 2, 18, 4 * HOUR),
    ("week", "Last week", 6, 28, 6 * HOUR),
    ("month", "Last month", 29, 30, DAY),
    ("3m", "Last 3 months", 89, 45, 2 * DAY),
    ("year", "Last year", 363, 52, 7 * DAY),
]


def _at(iso: str) -> datetime:
    d = datetime.fromisoformat(iso)
    return d if d.tzinfo else d.astimezone()


def spans(t: dict, now: datetime) -> list[tuple[datetime, datetime]]:
    """When an agent worked in this thread: one (start, end) per reply, and the run still going."""
    out, msgs = [], t.get("messages") or []
    for prev, m in zip(msgs, msgs[1:]):
        if m.get("role") != "agent":
            continue
        end = _at(m["time"])
        start = _at(m["started"]) if m.get("started") else max(_at(prev["time"]), end - CAP)
        if start < end:
            out.append((start, end))
    run = t.get("run")
    if run and run.get("started") and not run.get("stopped"):
        out.append((_at(run["started"]), now))
    return out


def period(key: str, now: datetime) -> tuple[datetime, int, timedelta]:
    """Where the period starts, its number of cells and their length."""
    _, _, back, n, size = next((r for r in RANGES if r[0] == key), RANGES[0])
    tonight = now.replace(hour=0, minute=0, second=0, microsecond=0) + DAY
    end = tonight - DAY if key == "yesterday" else tonight
    return end - n * size, n, size


def cells(sp: list[tuple[datetime, datetime]], start: datetime, n: int, size: timedelta) -> list[int]:
    """The seconds worked in each cell of the period."""
    out = [0.0] * n
    for a, b in sp:
        for i in range(n):
            lo, hi = start + i * size, start + (i + 1) * size
            if a < hi and b > lo:
                out[i] += (min(b, hi) - max(a, lo)).total_seconds()
    return [round(s) for s in out]


def _screen(day: date):
    return store.state_dir("zero") / "screen" / f"{day.isoformat()}.json"


def seen(wid: str, at: datetime | None = None) -> None:
    """The owner was on this workspace's screen this minute."""
    store.workspace(wid)  # KeyError if there is no such workspace
    at = at or datetime.now().astimezone()
    path, minute = _screen(at.date()), at.hour * 60 + at.minute
    with store.lock:
        days = store.read_json(path, {}) or {}
        if minute in days.get(wid, []):
            return
        days[wid] = sorted([*days.get(wid, []), minute])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(days), encoding="utf-8")
        store.ignore("zero", "screen/")  # the owner's own activity: never in the workspace's history


def screen(start: datetime, n: int, size: timedelta) -> dict[str, list[int]]:
    """The owner's seconds on each workspace's screen, in each cell of the period."""
    out: dict[str, list[int]] = {}
    day, last = start.date(), (start + n * size - timedelta(seconds=1)).date()
    while day <= last:
        midnight = datetime.combine(day, time()).astimezone()
        for wid, minutes in (store.read_json(_screen(day), {}) or {}).items():
            row = out.setdefault(wid, [0] * n)
            for m in minutes:
                i = int(((midnight + timedelta(minutes=m)) - start) / size)
                if 0 <= i < n:
                    row[i] += 60
        day += DAY
    return out


def counts(wid: str) -> dict:
    tasks = [r for r in records.find(wid, "task") if not r["fields"]["plan"] and r["fields"]["status"] != "done"]
    return {
        "threads": sum(1 for t in store.list_threads(wid) if not t.get("archived")),
        "tasks": len(tasks),
        "people": people.find(ws=wid, limit=1)["total"] if store.people_on(wid) else 0,
        "knowledge": len(store.list_knowledge(wid)),
        "agents": len(agents.listing(wid)),
    }


def overview(key: str = "today", wid: str = "zero") -> dict:
    """Zero's dashboard holds every workspace; another workspace's holds only itself."""
    now = datetime.now().astimezone()
    start, n, size = period(key, now)
    rows, mine = [], screen(start, n, size)
    shown = store.workspaces() if wid == "zero" else [store.workspace(wid)]  # KeyError if there is no such workspace
    for w in shown:
        wid = w["id"]
        sp = [s for t in store.list_threads(wid) for s in spans(t, now)]
        c = cells(sp, start, n, size)
        rows.append({"id": wid, "num": w["num"], "name": w["name"], "colour": w.get("colour"),
                     "seconds": sum(c), "cells": c, "counts": counts(wid),
                     "screen_seconds": sum(mine.get(wid, [])), "screen": mine.get(wid, [0] * n)})
    total = {k: sum(r["counts"][k] for r in rows) for k in ("threads", "tasks", "knowledge")}
    if wid == "zero":
        total["people"] = len(people.everyone())  # one address book for every workspace
        total["agents"] = len({(a["scope"], a["id"]) for w in shown for a in agents.listing(w["id"])})
    else:
        total |= {k: rows[0]["counts"][k] for k in ("people", "agents")}
    return {"range": key if any(r[0] == key for r in RANGES) else RANGES[0][0],
            "ranges": [{"key": k, "label": label} for k, label, *_ in RANGES],
            "start": start.isoformat(timespec="seconds"), "cell": int(size.total_seconds()),
            "seconds": sum(r["seconds"] for r in rows), "screen_seconds": sum(r["screen_seconds"] for r in rows), "workspaces": rows, "total": total}
