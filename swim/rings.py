"""Rings: the reminders of the owner's meetings, shown wherever they are in Swim (docs/CALENDAR.md, Notifications).

A Google event rings when the owner is invited to it (an attendee, not declined): at each reminder Google holds for it
(its own popups, or its calendar's default ones) and always 2 minutes before it starts. Every account is read, as Zero
reads them, whatever workspace is on screen. A ring names the workspace it belongs to (the first one whose Calendar takes
the event, else Zero), so a click opens the event there; it carries the link to join.

What is read: the next hours of every calendar, read live from Google every SOON seconds by the calendar routine
(`look`), else the copy kept (calendars.held). A ring answered (dismissed) stays quiet until its next reminder; what was
answered is kept in Zero's `runs/calendars/rung.json`.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta

from . import calendars, store

ALWAYS = 2  # minutes before the start: every meeting rings then, whatever Google says
AFTER = 10  # minutes after the start a ring still shows
AHEAD = 3  # hours read ahead
SOON = 240  # seconds between two live reads of the next hours
_soon: dict = {"at": 0.0, "events": None}


def _path():
    return store.home() / "zero" / ".swim" / "runs" / "calendars" / "rung.json"


def _rung() -> dict:
    return store.read_json(_path()) or {}


def look(now: datetime | None = None) -> None:
    """Read the next hours of every calendar from Google (the calendar routine calls it every minute or so)."""
    if time.monotonic() - _soon["at"] < SOON and _soon["events"] is not None:
        return
    now = now or datetime.now().astimezone()
    lo = now - timedelta(minutes=AFTER + 5)
    got, stale = calendars.live(store.workspace("zero"), lo, now + timedelta(hours=AHEAD))
    _soon.update(at=time.monotonic(), events=got)


def _events() -> list[dict]:
    if _soon["events"] is not None and time.monotonic() - _soon["at"] < SOON * 3:
        return _soon["events"]
    zero = store.workspace("zero")
    return [e for a in calendars.accounts(zero) for e in calendars.held(a)["events"]
            if calendars.mode(zero, a, e["calendar"]) != "off"]


_URL = re.compile(r"https?://[^\s<>\"')]+")
JOIN = ("meet.google.com", "zoom.us", "teams.microsoft.com", "whereby.com", "webex.com", "around.co", "gather.town")


def join(e: dict) -> str:
    """Where to join: the Meet link, else a video address in its place or description."""
    if e.get("meet"):
        return e["meet"]
    for text in (e.get("where", ""), e.get("description", "")):
        for u in _URL.findall(text or ""):
            if any(h in u for h in JOIN):
                return u
    return ""


def _home(e: dict) -> str:
    """The workspace an event belongs to: the first one whose Calendar takes it, else Zero."""
    for w in store.workspaces():
        if w["id"] != "zero" and calendars.on(w) and e["account"] in calendars.accounts(w):
            if calendars._taken(w, [e], calendars._filters(w["id"])):
                return w["id"]
    return "zero"


_due: dict = {}  # "due" -> (what it was made from, the rings)


def due(now: datetime | None = None) -> list[dict]:
    """The rings showing now, the nearest start first. Every open page asks every 15 seconds, and each answer read the
    calendars' copies whole: kept for the minute (a reminder fires on a minute, as meetings start on one), while the
    next hours read live, the copies and the rings answered stay the same."""
    now = now or datetime.now().astimezone()
    made_from = (int(now.timestamp() // 60), _soon["at"], id(_soon["events"]), str(_path()), store._stamp(str(_path())),
                 store._stamp(str(calendars._dir())), store.workspaces_stamp())
    kept = _due.get("due")
    if kept and kept[0] == made_from:
        return [dict(r) for r in kept[1]]
    out = _made(now)
    _due["due"] = (made_from, out)
    return [dict(r) for r in out]


def _made(now: datetime) -> list[dict]:
    rung, out, seen, me = _rung(), [], set(), calendars.mine()
    for e in _events():
        if not e.get("invited") or e.get("me") not in me or e["allday"] or e.get("declined"):  # in it themselves, not a colleague followed
            continue
        one = (e.get("uid") or e["key"], e["start"])
        if one in seen:
            continue
        start = datetime.fromisoformat(e["start"]).astimezone()
        if not start - timedelta(days=1) < now < start + timedelta(minutes=AFTER):
            continue
        times = sorted({ALWAYS, *(e.get("reminders") or [])}, reverse=True)  # the earliest first
        fired = [m for m in times if start - timedelta(minutes=m) <= now]
        if not fired:
            continue
        at = fired[-1]  # the latest reminder that came: the 2-minute one once it has come
        name = f"{one[0]}@{e['start']}"
        if name in rung and rung[name] <= at:  # answered at this reminder or a later one
            continue
        seen.add(one)
        out.append({"id": name, "key": e["key"], "uid": one[0], "title": e["title"], "start": e["start"], "end": e["end"],
                    "at": at, "in": round((start - now).total_seconds() / 60), "join": join(e), "link": e.get("link", ""),
                    "where": e.get("where", ""), "workspace": _home(e),
                    "monday": calendars.monday(date.fromisoformat(e["start"][:10])).isoformat()})
    return sorted(out, key=lambda r: r["start"])


def answer(rid: str, at: int) -> dict:
    """Dismissed: quiet until its next reminder (the 2-minute one still rings)."""
    with store.lock:
        rung = _rung()
        rung[rid] = min(at, rung.get(rid, at))
        cut = (date.today() - timedelta(days=2)).isoformat()
        rung = {k: v for k, v in rung.items() if k.rsplit("@", 1)[-1][:10] >= cut}
        _path().parent.mkdir(parents=True, exist_ok=True)
        store.write_json(_path(), rung)
    return {"ok": True}
