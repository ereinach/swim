"""The guardian: one per workspace, off until the owner turns it on in the workspace's Preferences.

It watches the owner's own time, not the agents'. It steps in when the owner has been on the workspace's screen
longer than they allowed for one day, or is on it outside the days and hours they keep for it, and it says why
they turned it on, in their words. It tries to unhook them: what they did today, that the agents carry on without
them, that the brain works better with time away.

The owner may snooze it, but only by writing what has to be done before they leave: the guardian quotes that back
when it returns, and the agent of every thread here reads it on each turn and steers toward it. "I'm stopping"
is a short snooze too, of a few minutes to wrap up, with nothing to write.

It is checked whenever the owner is here: on the web app's screen ping, once a minute, and after each message they
send. Settings are `guardian` in workspace.json; snoozes are the owner's own activity, kept by day in Zero's
`.swim/guardian/<day>.json`, out of git, like the screen time. Standard library only.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

from . import dashboard, store

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
SNOOZES = (15, 30, 60)  # minutes the owner may snooze for
WRAP_UP = 10  # minutes given to wrap up after "I'm stopping"

# One is said each time the guardian shows, in turn. Short, true, and never a scolding.
NUDGES = [
    "The agents carry on without you. That is what they are for: leaving does not stop the work.",
    "Ideas settle when you step away. The next good one tends to come on a walk, not in the next message.",
    "From inside, hyperfocus feels like flow. From outside, it has been a while.",
    "What else today deserves a piece of you? Something you will be glad, tonight, that you tended to.",
    "A brain that rests comes back sharper. Tomorrow's you will read this thread with fresh eyes.",
    "Stopping on a clear next step is a gift to tomorrow. Write it down, and go.",
]


def _hhmm(s) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", s):
        raise ValueError("a time is written HH:MM")
    h, m = s.split(":")
    return f"{int(h):02d}:{m}"


def clean(g: dict) -> dict:
    """The guardian's settings as the owner set them, checked."""
    hours = g.get("hours")
    hours = None if hours in (None, "") else float(hours)
    if hours is not None and not 0 < hours <= 24:
        raise ValueError("the daily limit is between 0 and 24 hours")
    days = sorted({int(d) for d in g.get("days", range(7))})
    if any(d not in range(7) for d in days):
        raise ValueError("days are 0 (Monday) to 6 (Sunday)")
    start, end = _hhmm(g.get("start")), _hhmm(g.get("end"))
    if bool(start) != bool(end):
        raise ValueError("give both the start and the end of the hours, or neither")
    on = bool(g.get("on"))
    why = (g.get("why") or "").strip()
    if on and not why:
        raise ValueError("say why you turn the guardian on: it reminds you when it steps in")
    return {"on": on, "why": why, "hours": hours, "days": days, "start": start, "end": end}


def settings(wid: str) -> dict:
    g = store.workspace(wid).get("guardian") or {}
    return {"on": False, "why": "", "hours": None, "days": list(range(7)), "start": "", "end": "", **g}


def _log(day: date):
    return store.state_dir("zero") / "guardian" / f"{day.isoformat()}.json"


def _snoozes(wid: str, day: date) -> list[dict]:
    return (store.read_json(_log(day), {}) or {}).get(wid, [])


def _add(wid: str, entry: dict, now: datetime) -> dict:
    store.workspace(wid)  # KeyError if there is no such workspace
    path = _log(now.date())
    with store.lock:
        days = store.read_json(path, {}) or {}
        days.setdefault(wid, []).append(entry)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(days), encoding="utf-8")
        store.ignore("zero", "guardian/")  # the owner's own activity: never in a workspace's history
    return entry


def snooze(wid: str, minutes: int, leave_when: str, now: datetime | None = None) -> dict:
    """Put the guardian off, once the owner has said what has to be done before they leave."""
    leave_when = (leave_when or "").strip()
    if not leave_when:
        raise ValueError("say what has to be done before you leave")
    if minutes not in SNOOZES:
        raise ValueError(f"a snooze lasts {', '.join(map(str, SNOOZES))} minutes")
    now = now or datetime.now().astimezone()
    return _add(wid, {"kind": "snooze", "at": now.isoformat(timespec="seconds"), "leave_when": leave_when,
                      "until": (now + timedelta(minutes=minutes)).isoformat(timespec="seconds")}, now)


def stop(wid: str, now: datetime | None = None) -> dict:
    """The owner says they are stopping: a few minutes to wrap up, then the guardian looks again."""
    now = now or datetime.now().astimezone()
    return _add(wid, {"kind": "stop", "at": now.isoformat(timespec="seconds"), "leave_when": "",
                      "until": (now + timedelta(minutes=WRAP_UP)).isoformat(timespec="seconds")}, now)


def _spent(minutes: float) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h} h {m:02d}" if h else f"{m} min"


def _window(g: dict) -> str:
    days = g["days"]
    if len(days) == 7:
        which = "every day"
    elif days == list(range(days[0], days[-1] + 1)) and len(days) > 2:
        which = f"{DAYS[days[0]]}–{DAYS[days[-1]]}"
    else:
        which = ", ".join(DAYS[d] for d in days) or "no day"
    return which + (f", {g['start']}–{g['end']}" if g["start"] else "")


def outside(g: dict, now: datetime) -> bool:
    """Whether now is outside the days and hours the owner keeps for this workspace."""
    if now.weekday() not in g["days"]:
        return True
    if not g["start"]:
        return False
    t, a, b = now.strftime("%H:%M"), g["start"], g["end"]
    return not (a <= t < b) if a <= b else (b <= t < a)  # 22:00–02:00 runs past midnight


def today(wid: str, now: datetime) -> dict:
    """What the owner did here today: screen minutes, messages sent, threads touched, the agents' minutes."""
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    screen = (store.read_json(dashboard._screen(now.date()), {}) or {}).get(wid, [])
    messages, threads, spans = 0, 0, []
    for t in store.list_threads(wid):
        mine = sum(1 for m in t.get("messages") or [] if m.get("role") == "user" and dashboard._at(m["time"]) >= midnight)
        messages += mine
        threads += bool(mine)
        spans += dashboard.spans(t, now)
    agents = dashboard.cells(spans, midnight, 1, dashboard.DAY)[0]
    return {"minutes": len(screen), "messages": messages, "threads": threads, "agent_minutes": agents // 60}


def check(wid: str, now: datetime | None = None) -> dict | None:
    """What the guardian says now, or None when it has nothing to say: it is off, nothing is crossed, or it is snoozed."""
    g = settings(wid)
    if not g["on"]:
        return None
    now = now or datetime.now().astimezone()
    name = store.workspace(wid)["name"]
    done = today(wid, now)
    reasons = []
    if g["hours"] and done["minutes"] >= g["hours"] * 60:
        reasons.append(f"You have been on {name} for {_spent(done['minutes'])} today. You gave it {_spent(g['hours'] * 60)}.")
    if outside(g, now):
        reasons.append(f"It is {DAYS[now.weekday()]} {now.strftime('%H:%M')}. You keep {name} to {_window(g)}.")
    if not reasons:
        return None
    past = _snoozes(wid, now.date())
    last = past[-1] if past else None
    if last and dashboard._at(last["until"]) > now:
        return None
    promise = None
    if last:
        ago = _spent((now - dashboard._at(last["at"])).total_seconds() / 60)
        promise = ({"text": f"{ago} ago, you said you were stopping.", "leave_when": ""} if last["kind"] == "stop" else
                   {"text": f"{ago} ago, you said you would leave once this was done:", "leave_when": last["leave_when"]})
    return {"reasons": reasons, "why": g["why"], "today": done, "promise": promise, "snoozes": len(past),
            "nudge": NUDGES[len(past) % len(NUDGES)], "minutes": list(SNOOZES), "wrap_up": WRAP_UP}


def for_agent(wid: str, now: datetime | None = None) -> str:
    """What the agent of a thread here reads with the owner's message, when the owner snoozed the guardian
    and said what has to be done before they leave: so the agent helps them get there, and no further."""
    g = settings(wid)
    now = now or datetime.now().astimezone()
    if not g["on"]:
        return ""
    promise = next((s["leave_when"] for s in reversed(_snoozes(wid, now.date())) if s["kind"] == "snooze"), "")
    if not promise:
        return ""
    late = (g["hours"] and today(wid, now)["minutes"] >= g["hours"] * 60) or outside(g, now)
    if not late:
        return ""
    return ("(From Swim's guardian, not the owner's words. The owner is past the time they allow themselves on this "
            f"workspace today, and said they would leave once this is done: \"{promise}\". Help them get there: stay on "
            "it, finish cleanly, propose no new work, and say plainly when it is done so they can go.)")
