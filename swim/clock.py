"""The clock: Swim's heartbeat. Every 30 seconds it sees which events have come due, and fires them.

    .swim/runs/calendar.json    what fired and when, what the owner saw or snoozed (not committed)

It reads the wall clock each time, never a long timer, so a Mac that slept fires on waking what came
due meanwhile, once, marked late. See docs/CALENDAR.md and, for the clock itself, docs/ROUTINES.md.

An event comes due at its start less its alert. What happens then depends on who it is for:
- the owner: an alert, which the page shows and hands to the browser or the Mac as a notification,
  until the owner dismisses it, snoozes it or marks it done. Its thread is marked Needs you;
- an agent: its note becomes a message in its thread, and the thread's agent takes a turn on it.
  An event with no thread starts one, with Main.

An event fires once for each time it is due: moving it to another time makes it due again. A series
(series.py) fires its dates: the last one that came due becomes a record of its own, which fires as any event,
done or not on its own. Dates missed while the Mac was off are not fired one by one.
A specialist's event (`agent`) runs in its thread with that agent, or starts one with it.
One clock per `SWIM_HOME`, held by a lock file, so a second server never fires twice.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta

from . import pulse, records, rrule, series, store, waitline

EVERY = 30  # seconds between two looks
LATE = 300  # an alert that fires this long after its time says it is late
STALE = 86400  # one this old is not fired at all: a past event written down, or a Mac off for days
WHO = "Calendar"  # who a message from the clock is signed by


def _ledger_path(wid: str):
    return store.state_dir(wid) / "runs" / "calendar.json"


def _ledger(wid: str) -> dict:
    return store.read_json(_ledger_path(wid)) or {}


def lead(f: dict) -> int | None:
    """Minutes before its start an event fires. An agent's event with no alert fires at its start: its alert is the
    owner's notification, never whether the agent works. An owner's event with no alert never fires."""
    if f["alert"] is not None:
        return f["alert"]
    return None if f["owner"] == "you" else 0


def due_at(f: dict) -> datetime | None:
    """When an event fires: its start less its alert. None for one that never does, and for a series, whose dates do."""
    if f["done"] or f["cancelled"] or f["rrule"] or lead(f) is None:
        return None
    return records.when(f["start"]) - timedelta(minutes=lead(f))


def tick(now: datetime | None = None, port: int = 4747) -> int:
    """Fire what has come due in every workspace. Returns how many fired."""
    now, fired = now or datetime.now().astimezone(), 0
    for ws in store.workspaces():
        wid = ws["id"]
        try:
            fired += _tick(wid, now, port)
        except Exception as exc:  # tried again at the next look
            print(f"The calendar of {wid} was not read: {exc}", file=sys.stderr)
    return fired


def _record(ledger: dict, rid: str, at: datetime, now: datetime, owner: str) -> bool:
    """Write down that an event fired for the time `at`. False when it is too old to fire."""
    late = (now - at).total_seconds()
    ledger[rid] = {"at": at.isoformat(), "fired": now.isoformat(timespec="seconds"),
                   "late": late > LATE, "seen": owner != "you" or late > STALE}
    if late > STALE:
        ledger[rid]["skipped"] = "too old"
    return late <= STALE


def _due_dates(wid: str, s: dict, ledger: dict, now: datetime) -> list[str]:
    """The series' dates that came due since it last fired (or since it was made), not taken off nor moved."""
    f, key = s["fields"], f"series:{s['id']}"
    if f["done"] or lead(f) is None:
        return []
    alert = timedelta(minutes=lead(f))
    floor = datetime.fromisoformat(ledger[key]["last"]) if key in ledger else records.when(s["created"]["at"]) - timedelta(seconds=LATE)
    naive = lambda d: d.astimezone().replace(tzinfo=None)  # noqa: E731
    found = rrule.dates(rrule.parse(f["rrule"]), f["start"], after=naive(floor) + alert - timedelta(days=1),
                        before=naive(now) + alert + timedelta(days=1), limit=5000)
    own = series.exceptions(wid, s["id"])
    out = []
    for d in found:
        occ = rrule.write(d, f["start"])
        if occ not in own and floor < records.when(occ) - alert <= now:
            out.append(occ)
    return out


def _tick(wid: str, now: datetime, port: int) -> int:
    from . import compose
    compose.due(wid, now)  # the emails the owner set for later
    with store.lock:
        ledger, todo, dated = _ledger(wid), [], []
        before = json.dumps(ledger, sort_keys=True)
        for r in records.find(wid, "event"):
            if r["fields"]["rrule"]:
                dated.append(r)
                continue
            at = due_at(r["fields"])
            if at is None or at > now:
                continue
            seen = ledger.get(r["id"])
            if seen and seen["at"] == at.isoformat():  # it fired for this time already
                snooze = seen.get("snooze")
                if snooze and datetime.fromisoformat(snooze) <= now:  # the owner said: later. It is later.
                    seen.update(snooze=None, seen=False, fired=now.isoformat(timespec="seconds"))
                continue
            if _record(ledger, r["id"], at, now, r["fields"]["owner"]):
                todo.append(r)
        # a series fires its last date that came due, once: a Mac off for a while does not fire each one it missed
        for s in dated:
            occs = _due_dates(wid, s, ledger, now)
            if not occs:
                continue
            at = records.when(occs[-1]) - timedelta(minutes=lead(s["fields"]))
            ledger[f"series:{s['id']}"] = {"last": at.isoformat(), "missed": len(occs) - 1}
            if (now - at).total_seconds() > STALE:
                continue
            try:
                r = series.occur(wid, s["id"], occs[-1], by=WHO)  # the date becomes a record of its own
            except (records.Refused, KeyError, ValueError) as exc:  # one series that cannot fire (its agent gone) stops no other
                print(f"{s['fields']['title']} ({s['id']}) of {wid} did not fire: {exc}", file=sys.stderr)
                ledger[f"series:{s['id']}"]["failed"] = str(exc)
                continue
            _record(ledger, r["id"], at, now, r["fields"]["owner"])
            todo.append(r)
        if json.dumps(ledger, sort_keys=True) != before:  # written only when it changed: each write makes every open page refresh
            store.write_json(_ledger_path(wid), ledger)
    for r in todo:
        _fire(wid, r, port)
    return len(todo)


def _fire(wid: str, r: dict, port: int) -> None:
    from . import habits
    f, tid = r["fields"], r["fields"]["thread"]
    habits.happened(wid, "event.due", f["title"], tid, r["created"]["by"])  # a habit's own alert sets off nothing
    if f["owner"] == "you":
        if tid:
            try:
                store.update_thread(wid, tid, needs_you=True, unread=True)
            except KeyError:
                pass
        return
    from . import agent  # agent imports much of Swim; the clock is read by it too
    text = f"{WHO}: **{f['title']}**, set for {f['start']}." + (f"\n\n{f['note']}" if f["note"] else "")
    try:
        if apart(f):  # a run of its own, light, that reports to the event's thread
            agent.start(wid, _run(wid, r, text), port)
            return
        if tid:
            store.add_message(wid, tid, WHO, "user", text, pending=True)
        else:
            tid = _home(wid, r, text)
        agent.start(wid, tid, port)
    except KeyError:  # its thread is gone: start a new one
        agent.start(wid, _home(wid, r, text), port)


def _home(wid: str, r: dict, text: str) -> str:
    """A thread for an agent's event that has none: started with its agent, and kept by its series for the next dates.
    A background one (store.quiet): the owner sees it only when it needs them."""
    f = r["fields"]
    tid = store.create_thread(wid, text, who=WHO, agent_id=f["agent"] or "", background=True)["id"]
    records.update(wid, "event", r["id"], {"thread": tid}, by=WHO)
    if f["series"]:
        records.update(wid, "event", f["series"], {"thread": tid}, by=WHO)
    return tid


REPORTS = 3  # the last reports of its series a run is given
RUN = ("\n\n(From Swim: this is one date of a series, run in a thread of its own so that it starts light, with none of "
       "the past runs' conversation. When your turn ends, Swim adds your reply to the series' thread, {ref}, as a report: the "
       "owner reads it there and follows up there. So write your reply as that report: what you found or did, what changed "
       "since the last report, in a few lines; when nothing changed, one line. Cards for the owner (an email, a question) "
       "stay here, and this thread shows to them while they wait. {past})")
PAST = ("The last reports of this series, newest last, are below; for anything older, read the series' thread "
        "(`GET $SWIM_URL/api/ws/{wid}/source?ref={ref}`).\n\n{reports}")


def apart(f: dict) -> bool:
    """Whether an agent's event runs in a run thread of its own: `apart` when set, else every date of a series."""
    return f["apart"] if f.get("apart") is not None else bool(f.get("series") or f.get("rrule"))


def _run(wid: str, r: dict, text: str) -> str:
    """A run thread for one date of an agent's event: started from the event's note alone, with the last reports of its
    series, and reporting to the event's thread (`reports`, agent._report), made the first time when it has none.
    Its branch starts from the folder and merges there, as any thread's: the thread it reports to holds no work."""
    f = r["fields"]
    home = None
    if f["thread"]:
        try:
            home = store.get_thread(wid, f["thread"])
        except KeyError:
            pass
    if home is None:
        home = store.create_thread(wid, f"{f['title']}\n\nEach date of this runs in a thread of its own, which reports here.",
                                   who=WHO, agent_id=f["agent"] or "", background=True, empty=True)
        store.add_message(wid, home["id"], WHO, "user", f["title"] + "\n\nEach date of this runs in a thread of its own, which reports here.")
        records.update(wid, "event", r["id"], {"thread": home["id"]}, by=WHO)
        if f["series"]:
            records.update(wid, "event", f["series"], {"thread": home["id"]}, by=WHO)
    key, ref = f["series"] or r["id"], f"swim:thread/{wid}/{home['id']}"
    last = [m for m in home["messages"] if (m.get("report") or {}).get("series") == key][-REPORTS:]
    past = PAST.format(wid=wid, ref=ref, reports="\n\n---\n\n".join(f"{m['time'][:16]}:\n{m['text']}" for m in last)) if last else \
        f"There is no report of this series yet: what came before may be in the series' thread, `GET $SWIM_URL/api/ws/{wid}/source?ref={ref}`."
    run = store.create_thread(wid, text + RUN.format(ref=ref, past=past), who=WHO, agent_id=home.get("agent_id") or f["agent"] or "",
                              model=home.get("model") or "", effort=home.get("effort") or "", background=True)
    store.update_thread(wid, run["id"], reports={"thread": home["id"], "series": key})
    return run["id"]


# ------------------------------------------------------------------- the owner's alerts

KEPT = 60.0  # seconds the alerts are given again while nothing was announced in any workspace: a safety net only
_kept: dict = {}  # "alerts" -> (each workspace's pulse.own, when they were made, the alerts)


def alerts() -> list[dict]:
    """The owner's alerts that fired and are still waiting for them, in every workspace, oldest first. Every open page
    asks every 15 seconds: kept until the pulse names a workspace (its ledger and its events are written through
    store.write_json, as the clock and the owner's answer do), KEPT seconds at most."""
    spaces = store.workspaces()
    mark = (str(store.home()), *((w["id"], pulse.own(w["id"])) for w in spaces))
    now, kept = time.monotonic(), _kept.get("alerts")
    if kept and kept[0] == mark and now - kept[1] < KEPT:
        return [dict(a) for a in kept[2]]
    out = _alerts(spaces)
    _kept["alerts"] = (mark, now, out)
    return [dict(a) for a in out]


def _alerts(spaces: list[dict]) -> list[dict]:
    out = []
    for ws in spaces:
        for rid, seen in _ledger(ws["id"]).items():
            if seen.get("seen", True):  # a series' own line says when it last fired, nothing to answer
                continue
            try:
                r = records.get(ws["id"], "event", rid)
            except KeyError:
                continue
            f = r["fields"]
            if f["done"] or f["owner"] != "you" or due_at(f) is None or due_at(f).isoformat() != seen["at"]:
                continue
            out.append({"workspace": ws["id"], "id": rid, "title": f["title"], "start": f["start"], "note": f["note"],
                        "thread": f["thread"], "late": seen["late"], "fired": seen["fired"]})
    return sorted(out, key=lambda a: a["fired"])


def answer(wid: str, rid: str, do: str, minutes: int = 10) -> dict:
    """The owner's answer to an alert: "seen" (dismissed), "snooze" for some minutes, or "done"."""
    if do not in ("seen", "snooze", "done"):
        raise ValueError("an alert is seen, snoozed or done")
    records.get(wid, "event", rid)
    if do == "done":
        records.update(wid, "event", rid, {"done": True}, by="you")
    with store.lock:
        ledger = _ledger(wid)
        seen = ledger.get(rid)
        if seen is None:
            raise KeyError(rid)
        seen["seen"] = True
        if do == "snooze":
            seen["snooze"] = (datetime.now().astimezone() + timedelta(minutes=max(1, minutes))).isoformat(timespec="seconds")
        store.write_json(_ledger_path(wid), ledger)
    return {"ok": True}


# ------------------------------------------------------------------- running

def start(port: int, every: int = EVERY) -> threading.Event | None:
    """Look every `every` seconds, if no other server on this computer holds the clock. Set the event to stop.
    Off under pytest: tests call `tick` themselves."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return None
    try:
        import fcntl
    except ImportError:  # Windows: no lock, one server is the usual case
        held = None
    else:
        store.home().mkdir(parents=True, exist_ok=True)
        held = open(store.home() / "clock.lock", "w")
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:  # another server keeps the time
            held.close()
            return None
    stop = threading.Event()

    def run() -> None:
        wait = 5  # a first look soon after Swim starts, for what came due while it was off
        while not stop.wait(wait):
            wait = every
            tick(port=port)
            try:
                waitline.wake(port)  # the automated turns that wait for their turn
            except Exception as exc:  # tried again at the next look
                print(f"The line was not looked at: {exc}", file=sys.stderr)
        if held:
            held.close()

    threading.Thread(target=run, daemon=True, name="clock").start()
    return stop
