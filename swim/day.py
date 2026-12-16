"""The owner's day: the goals they set in the morning, where they stand on the hour, and the guardian's voice.

Intentionality and accountability, set once in Settings, in the Guardian tab (`accountability` in Zero's
workspace.json; global, never per workspace):

- The morning box. On the days the owner picked, the first time they open Swim, a full screen asks for the day's
  goals before letting them in. They may skip it; it comes back every `again` minutes until a goal is written.
  One line, one goal: `#kestrel` names its workspace, `+` a task of a backlog (one that is there, matched by its
  title, or a new one), `@` someone of People. Each goal is tied to a task of its workspace's backlog, due today.
- The day is a record of Zero (`day`): its goals, each with its workspace, task and people, done or not, and the
  check-ins. Zero's Main reads it on each turn (`for_agent`), with what could come next from every backlog (`next_up`: due today, left from days before, ready or almost). The page "My day" (`#/day`) shows it, alone.
- At :55 of each hour, while the owner is using Swim, a take-over shows the day's list and asks where they stand. It
  cannot be closed for `hold` seconds. Once the day is wrapped (reviewed), it no longer comes, nor does the voice. What Swim found out by itself shows beside each goal (`progress`): its task done,
  its thread running or merged, a mail sent to the person. The answer is a check-in on the day.
- The evening review. From the `evening` hour, a sheet reads the day back (done, open, the check-ins) and asks a few
  words and, for each goal still open, whether it goes on to the next day (the default) the goals are asked for (its task due then, and
  the line waiting in the next morning box, to keep or change), is postponed, or is deleted (its task back in the
  backlog, with no due day). Wrap my day closes the day; Keep working puts it off for the rest of the day (`working`), the hours
  still coming, until the owner wraps from "My day". A day never
  reviewed asks the same the next day: "My day" lists every task past its due day, to put back on today, postpone or delete.
- Postponed. A task postponed has no due day and counts the times it was put off (`postponed` on the task). It waits at
  the bottom of "My day", with its count, until the owner puts it back on a day or deletes it (the count starts again).
- The week's goals. A week is a record of Zero too (`week`, the ISO week): a few goals, written on "My day" or in the
  first morning box of the week. A line of the day names the one it is under with `*`; the day's list is grouped by them.
- The guardian speaks, out loud, when the list does not move or when more than `drift` % of the day's screen time
  went to workspaces no goal is for: once an hour at most, never during a meeting. What it says is written by one
  step on Haiku, in the tone the owner's words for it ask for (`words`); the page says it with the system's voice.

The page asks `look` every half minute while the owner is there. What was shown and said is the owner's own
activity, kept by day in Zero's `.swim/day/<day>.json`, out of git, like the guardian's snoozes. Standard library only.
"""
from __future__ import annotations

import json
import re
import sys
import threading
from datetime import date, datetime, timedelta

from . import dashboard, people, records, store

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DEFAULTS = {"goals": False, "days": [0, 1, 2, 3, 4], "again": 10, "hourly": False, "hold": 10, "voice": False,
            "drift": 20, "words": "", "evening": "18:00"}
AT_MINUTE = 55  # the take-over comes at :55, before the hour turns, and until the hour does
STALL = timedelta(hours=2)  # the list has not moved for this long: the guardian may speak
SPEAK_EVERY = timedelta(hours=1)  # the guardian speaks once an hour at most
DRIFT_FROM = 30  # minutes of screen time before the drift counts
MODEL = "haiku"


# ------------------------------------------------------------------- settings

def clean(a: dict) -> dict:
    """The settings as the owner set them, checked."""
    out = {**DEFAULTS, **{k: v for k, v in (a or {}).items() if k in DEFAULTS}}
    days = sorted({int(d) for d in out["days"]})
    if any(d not in range(7) for d in days):
        raise ValueError("days are 0 (Monday) to 6 (Sunday)")
    try:
        again, hold, drift = int(out["again"]), int(out["hold"]), int(out["drift"])
    except (TypeError, ValueError):
        raise ValueError("the minutes, seconds and percentage are whole numbers") from None
    if not 1 <= again <= 240:
        raise ValueError("the morning box comes back after 1 to 240 minutes")
    if not 0 <= hold <= 120:
        raise ValueError("the take-over holds 0 to 120 seconds")
    if not 1 <= drift <= 100:
        raise ValueError("the drift is between 1 and 100 %")
    evening = str(out["evening"] or "").strip()
    if evening and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", evening):
        raise ValueError("the evening review's time is written HH:MM, or left empty for none")
    return {"goals": bool(out["goals"]), "days": days, "again": again, "hourly": bool(out["hourly"]), "hold": hold,
            "voice": bool(out["voice"]), "drift": drift, "words": str(out["words"] or "").strip(), "evening": evening}


def settings() -> dict:
    return {**DEFAULTS, **(store.workspace("zero").get("accountability") or {})}


# ------------------------------------------------------------------- the day, a record of Zero

def _now(now: datetime | None) -> datetime:
    return now or datetime.now().astimezone()


def record(day: date) -> dict | None:
    return next(iter(records.find("zero", "day", date=day.isoformat())), None)


def _log(day: date):
    return store.state_dir("zero") / "day" / f"{day.isoformat()}.json"


def _seen(day: date) -> dict:
    return {"skipped": "", "evening_skipped": "", "working": False, "hours": [], "spoke": "", "said": [],
            **(store.read_json(_log(day), {}) or {})}


def _note(day: date, **changes) -> dict:
    """What was shown and said today: the owner's own activity, out of git."""
    path = _log(day)
    with store.lock:
        s = {**_seen(day), **changes}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(s), encoding="utf-8")
        store.ignore("zero", "day/")
    return s


def _slugs() -> list[str]:
    return [w["id"] for w in store.workspaces()]


def _tasks(wid: str) -> list[dict]:
    return [r for r in records.find(wid, "task") if not r["fields"]["plan"] and r["fields"]["kind"] == "task"]


def _longest(words: list[str], names: dict[str, object]) -> tuple[object, int]:
    """The longest run of words at the start of `words` that is one of `names` (lowercase), and its length."""
    for n in range(len(words), 0, -1):
        hit = names.get(" ".join(words[:n]).lower())
        if hit:
            return hit, n
    return None, 0


MARK = re.compile(r"(?<!\S)([#+@*])")


def _week_mark(line: str, now: datetime | None) -> tuple[str, str]:
    """The `*` that names a goal of the week, taken out of the line first: a goal's text may hold marks of its own
    (`*Ship the offer #acme`), which would cut it. The line without it, and the goal's id ("" when none)."""
    if "*" not in line:
        return line, ""
    goals = sorted(((" ".join(g["text"].split()), g["id"]) for g in week_goals(_now(now).date())),
                   key=lambda g: -len(g[0]))
    low = line.lower()
    for at in (m.start() for m in re.finditer(r"(?<!\S)\*", line)):
        for text, gid in goals:
            end = at + 1 + len(text)
            if text and low[at + 1:end] == text.lower() and (end == len(line) or line[end] == " "):
                return " ".join((line[:at] + line[end:]).split()), gid
    return line, ""


def parse(line: str, now: datetime | None = None) -> dict:
    """One line of the morning box: `{text, workspace, task, title, people, goal}`. `task` is the id of a task of the
    backlog its `+` names (matched by title, in its workspace, or in all when none is named), `title` the title
    of a new one; `people`, the ids its `@`s name; `goal`, the id of the goal of the week its `*` names. Words that
    match nothing stay words."""
    whole = " ".join(line.split())
    line, goal = _week_mark(whole, now)
    parts = MARK.split(line)  # text, mark, text, mark, text...
    ws, task, title, who, text = None, None, "", [], [parts[0]]
    slugs = _slugs()
    for mark, rest in zip(parts[1::2], parts[2::2]):
        words = rest.split()
        if mark == "#" and words and words[0].lower() in slugs and not ws:
            ws = words[0].lower()
            text.append(" ".join(words[1:]))
            continue
        if mark == "@":
            names = {p["name"].lower(): p["id"] for p in people.everyone() if p.get("name")}
            pid, n = _longest(words, names)
            if pid:
                who.append(pid)
                text.append("@" + " ".join(words))
                continue
        if mark == "+":
            pool = [(w, r) for w in ([ws] if ws else slugs) for r in _tasks(w) if r["fields"]["status"] != "done"]
            hit, n = _longest(words, {r["fields"]["title"].lower(): (w, r) for w, r in pool})
            if hit:
                ws = ws or hit[0]
                task = hit[1]["id"]
                text.append(" ".join(words))
                continue
            title = title or " ".join(words)
            text.append(" ".join(words))
            continue
        text.append(mark + rest)
    text = " ".join(" ".join(text).split())
    return {"text": text or whole, "workspace": ws or "zero", "task": task, "title": title,
            "people": list(dict.fromkeys(who)), "goal": goal}


def set_goals(lines: list[str], now: datetime | None = None) -> dict:
    """Add the morning box's lines to today's goals. Each is tied to a task of its workspace's backlog, due today:
    the one its `+` names, or a new one."""
    now = _now(now)
    today = now.date().isoformat()
    r = record(now.date())
    goals = list(r["fields"]["goals"]) if r else []
    carried = {c["task"]: c["from"] for c in waiting(now)}
    for line in lines:
        if not line.strip():
            continue
        g = parse(line, now)
        wid = g["workspace"]
        if g["task"]:
            t = records.get(wid, "task", g["task"])
            changes = {"due": today} if not t["fields"]["due"] or t["fields"]["due"] > today else {}
            if g["people"]:
                changes["people"] = list(dict.fromkeys([*t["fields"]["people"], *g["people"]]))
            if changes:
                records.update(wid, "task", g["task"], changes, "you")
        else:
            t = records.create(wid, "task", {"title": g["title"] or g["text"], "due": today, "people": g["people"],
                                             "note": "One of the day's goals, from the morning box."}, "you")
        if any(x["task"] == t["id"] for x in goals):
            continue  # already on today's list (put back after it was postponed this evening): its task is due again
        goals.append({"id": f"g{len(goals) + 1}", "text": g["text"], "workspace": wid, "task": t["id"],
                      "people": g["people"], "carried": carried.get(t["id"], ""),
                      "goal": g["goal"] or _links(now).get(t["id"], "") or _homes(now.date()).get(wid, "")})
    if not goals:
        raise ValueError("write at least one goal")
    if r:
        r = records.update("zero", "day", r["id"], {"goals": goals}, "you")
    else:
        r = records.create("zero", "day", {"date": today, "goals": goals}, "you")
    return view(now)


def _on(now: datetime, on: str = "") -> date:
    """The day a sheet was opened for: a sheet left open past midnight still answers for its own day."""
    try:
        return date.fromisoformat(on) if on else now.date()
    except ValueError:
        raise ValueError("a day is written YYYY-MM-DD") from None


def tick(gid: str, done: bool, now: datetime | None = None, on: str = "") -> dict:
    """A goal ticked or unticked: its task follows."""
    now = _now(now)
    r = record(_on(now, on))
    if not r:
        raise KeyError(gid)
    goals = [dict(g) for g in r["fields"]["goals"]]
    g = next((g for g in goals if g["id"] == gid), None)
    if not g:
        raise KeyError(gid)
    g["done"], g["done_at"] = bool(done), now.isoformat(timespec="seconds") if done else ""
    records.update("zero", "day", r["id"], {"goals": goals}, "you")
    if g["task"]:
        try:
            records.update(g["workspace"], "task", g["task"], {"status": "done" if done else "todo"}, "you")
        except (KeyError, records.Refused):
            pass  # the task was removed meanwhile: the goal stands on its own
    return view(now)


def check_in(text: str, done: list[str], now: datetime | None = None, on: str = "") -> dict:
    """The owner's answer on the hour: a few words, and the goals they ticked."""
    now = _now(now)
    r = record(_on(now, on))
    if not r:
        raise ValueError("there are no goals today")
    for gid in done:
        if any(g["id"] == gid and not g["done"] for g in r["fields"]["goals"]):
            tick(gid, True, now, on)
    r = record(_on(now, on))
    seen = [f"{g['text']}: {', '.join(p)}" for g in r["fields"]["goals"] if (p := progress(g, now))]
    entry = {"at": now.isoformat(timespec="seconds"), "text": (text or "").strip(), "done": list(done), "seen": seen}
    records.update("zero", "day", r["id"], {"checkins": [*r["fields"]["checkins"], entry]}, "you")
    return view(now)


# ------------------------------------------------------------------- the evening review

def next_day(now: datetime) -> date:
    """The next day the goals are asked for (tomorrow when none is picked)."""
    days = settings()["days"] or list(range(7))
    d = now.date() + timedelta(days=1)
    while d.weekday() not in days:
        d += timedelta(days=1)
    return d


def review(text: str, carry: list[str], now: datetime | None = None, on: str = "", postpone: list[str] = (),
           drop: list[str] | None = None) -> dict:
    """The day wrapped: a few words, and each goal still open carried to the next day, postponed or let go. Given
    `drop`, what is neither postponed nor let go is carried, whatever `carry` says: the next day is the default. A goal
    carried has its task due that day, and waits as a line in its morning box; one postponed waits at the bottom of
    the day, counted; one let go has its task back in the backlog with no due day."""
    now = _now(now)
    r = record(_on(now, on))
    if not r or not r["fields"]["goals"]:
        raise ValueError("there are no goals that day")
    then = max(next_day(datetime.combine(_on(now, on), datetime.min.time(), now.tzinfo)), now.date()).isoformat()
    open_ = [g for g in r["fields"]["goals"] if not g["done"]]
    if drop is not None:
        carry = [g["id"] for g in open_ if g["id"] not in drop and g["id"] not in postpone]
    carry = [g["id"] for g in open_ if g["id"] in carry]
    postpone = [g["id"] for g in open_ if g["id"] in postpone and g["id"] not in carry]
    drop = [g["id"] for g in open_ if g["id"] not in carry and g["id"] not in postpone]
    was = r["fields"]["review"] or {}
    for g in open_:
        if not g["task"]:
            continue
        if g["id"] in carry:
            _put(g["workspace"], g["task"], due=then)
        elif g["id"] in postpone:
            if g["id"] not in (was.get("postpone") or []):  # reviewed again: not counted twice
                postponed_task(g["workspace"], g["task"])
        else:
            _put(g["workspace"], g["task"], due=None, postponed=0)
    entry = {"at": now.isoformat(timespec="seconds"), "text": (text or "").strip(), "carry": carry,
             "postpone": postpone, "drop": drop}
    records.update("zero", "day", r["id"], {"review": entry}, "you")
    return view(now)


def _put(workspace: str, task: str, **changes) -> None:
    """Change a task of a backlog, when it is still there."""
    try:
        records.update(workspace, "task", task, changes, "you")
    except (KeyError, records.Refused):
        pass  # the task was removed meanwhile


def postponed_task(workspace: str, task: str) -> None:
    """A task postponed: no due day, and one more time on its count."""
    try:
        times = records.get(workspace, "task", task)["fields"]["postponed"]
    except KeyError:
        return
    _put(workspace, task, due=None, postponed=times + 1)


def _line(g: dict, star: str = "") -> str:
    """A goal written again as a line of the morning box: its workspace, its task by title, its people, and the
    goal of the week it is under (`star`, its text)."""
    title = g["text"]
    try:
        t = records.get(g["workspace"], "task", g["task"]) if g["task"] else None
        if t and t["fields"]["status"] != "done":
            title = "+" + t["fields"]["title"]
    except KeyError:
        pass
    who = " ".join("@" + _name(p) for p in g["people"] if "@" + _name(p) not in title)
    return " ".join(x for x in (f"#{g['workspace']}", title, who, "*" + star if star else "") if x)


def waiting(now: datetime | None = None, back: int = 7) -> list[dict]:
    """The goals carried to today, as lines for the morning box: `{line, task, workspace, from}`. The last day
    with goals decides: its review's carried goals, or, when it was never reviewed, the goals left open."""
    now = _now(now)
    stars = {g["id"]: g["text"] for g in week_goals(now.date())}
    for n in range(1, back + 1):
        d = now.date() - timedelta(days=n)
        r = record(d)
        if not r or not r["fields"]["goals"]:
            continue
        rv = r["fields"]["review"]
        one = lambda g: {"line": _line(g, stars.get(g.get("goal", ""), "")), "task": g["task"],
                         "workspace": g["workspace"], "from": d.isoformat()}
        if not rv:
            return [one(g) for g in r["fields"]["goals"] if not g["done"] and _alive(g, now)]
        if next_day(datetime.combine(d, datetime.min.time())) > now.date():
            return []  # carried to a day still to come
        return [one(g) for g in r["fields"]["goals"] if g["id"] in rv["carry"]]
    return []


def _alive(g: dict, now: datetime) -> bool:
    """A goal left open that is still wanted: its task exists, is not done and still has a due day."""
    if not g["task"]:
        return False
    try:
        t = records.get(g["workspace"], "task", g["task"])
    except KeyError:
        return False
    return t["fields"]["status"] != "done" and bool(t["fields"]["due"]) and t["fields"]["due"] < now.date().isoformat()


def _mine(now: datetime):
    """Every open task of the owner's, in any workspace, with the line that names it: `(workspace, task, line)`.
    The line names the goal of the week the task was last under, this week."""
    links = _links(now)
    stars = {g["id"]: g["text"] for g in week_goals(now.date())}
    for w in _slugs():
        for t in _tasks(w):
            f = t["fields"]
            if f["status"] != "done" and f["owner"] == "you":
                star = stars.get(links.get(t["id"], ""), "")
                yield w, t, f"#{w} +{f['title']}" + (f" *{star}" if star else "")


def unfinished(now: datetime | None = None) -> list[dict]:
    """Every task of the owner's still open past its due day, in any workspace, and not taken into today: the
    owner puts it back on today, postpones it or deletes it. Oldest first."""
    now = _now(now)
    r = record(now.date())
    taken = {g["task"] for g in r["fields"]["goals"]} if r else set()
    today = now.date().isoformat()
    out = [{"line": line, "task": t["id"], "workspace": w, "from": t["fields"]["due"], "times": t["fields"]["postponed"]}
           for w, t, line in _mine(now) if t["fields"]["due"] and t["fields"]["due"] < today and t["id"] not in taken]
    return sorted(out, key=lambda u: u["from"])


def postponed(now: datetime | None = None) -> list[dict]:
    """The tasks the owner postponed, in any workspace: no due day, and the times each was put off. The most
    postponed first."""
    now = _now(now)
    out = [{"line": line, "task": t["id"], "workspace": w, "title": t["fields"]["title"], "times": t["fields"]["postponed"]}
           for w, t, line in _mine(now) if t["fields"]["postponed"] and not t["fields"]["due"]]
    return sorted(out, key=lambda u: -u["times"])


def postpone(workspace: str, task: str, now: datetime | None = None) -> dict:
    """An unfinished task postponed: it waits at the bottom of the day, counted, until it is put back or deleted."""
    postponed_task(workspace, task)
    return view(_now(now))


def let_go(workspace: str, task: str, now: datetime | None = None) -> dict:
    """An unfinished or postponed task deleted from the day: it goes back to the backlog with no due day, its count
    of postponements starts again."""
    _put(workspace, task, due=None, postponed=0)
    return view(_now(now))


# ------------------------------------------------------------------- the week's goals

def week_key(day: date) -> str:
    """The ISO week of a day, "2026-W50": Monday first."""
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def week_record(day: date) -> dict | None:
    return next(iter(records.find("zero", "week", week=week_key(day))), None)


def week_goals(day: date) -> list[dict]:
    r = week_record(day)
    return r["fields"]["goals"] if r else []


def _week_ws(text: str, names: dict[str, str]) -> str:
    """The workspace a goal of the week names with `#`, by its slug or its name ("#jane park"), or ""."""
    parts = MARK.split(text)
    for mark, rest in zip(parts[1::2], parts[2::2]):
        if mark == "#":
            hit, _ = _longest(rest.split(), names)
            if hit:
                return hit
    return ""


def _ws_names() -> dict[str, str]:
    """Every workspace by its slug and its name, lowercased: `{word: workspace id}`."""
    names = {}
    for w in store.workspaces():
        names[w["id"].lower()] = w["id"]
        names.setdefault(" ".join(str(w.get("name") or "").split()).lower(), w["id"])
    return names


def _homes(day: date) -> dict[str, str]:
    """The goal of the week each workspace's todos go under when their line names none: the first open goal of the
    week whose text names that workspace with `#`. `{workspace: goal id}`."""
    names = _ws_names()
    out = {}
    for k in week_goals(day):
        wid = _week_ws(k["text"], names) if not k.get("done") else ""
        if wid:
            out.setdefault(wid, k["id"])
    return out


def _links(now: datetime) -> dict[str, str]:
    """Which goal of the week each task was last under, from this week's days: `{task: goal id}`."""
    monday = (now.date() - timedelta(days=now.weekday())).isoformat()
    out = {}
    for r in sorted(records.find("zero", "day"), key=lambda r: r["fields"]["date"]):
        if monday <= r["fields"]["date"] <= now.date().isoformat():
            out.update({g["task"]: g["goal"] for g in r["fields"]["goals"] if g.get("goal") and g["task"]})
    return out


def set_week(lines: list[str], now: datetime | None = None) -> dict:
    """Add goals to this week, one a line."""
    now = _now(now)
    key = week_key(now.date())
    r = week_record(now.date())
    goals = list(r["fields"]["goals"]) if r else []
    n = max([int(g["id"].rsplit("-", 1)[1]) for g in goals], default=0)
    for line in lines:
        text = " ".join(line.split()).lstrip("*").strip()
        if text and text.lower() not in {g["text"].lower() for g in goals}:
            n += 1
            goals.append({"id": f"{key}-{n}", "text": text})
    if not goals:
        raise ValueError("write at least one goal")
    if r:
        records.update("zero", "week", r["id"], {"goals": goals}, "you")
    else:
        records.create("zero", "week", {"week": key, "goals": goals}, "you")
    return view(now)


def week_tick(gid: str, done: bool, now: datetime | None = None) -> dict:
    """A goal of the week ticked or unticked."""
    now = _now(now)
    r = week_record(now.date())
    goals = [dict(g) for g in r["fields"]["goals"]] if r else []
    g = next((g for g in goals if g["id"] == gid), None)
    if not g:
        raise KeyError(gid)
    g["done"], g["done_at"] = bool(done), now.isoformat(timespec="seconds") if done else ""
    records.update("zero", "week", r["id"], {"goals": goals}, "you")
    return view(now)


def week_drop(gid: str, now: datetime | None = None) -> dict:
    """A goal of the week removed: what was under it stays on its day, under no goal."""
    now = _now(now)
    r = week_record(now.date())
    if not r or not any(g["id"] == gid for g in r["fields"]["goals"]):
        raise KeyError(gid)
    records.update("zero", "week", r["id"], {"goals": [g for g in r["fields"]["goals"] if g["id"] != gid]}, "you")
    return view(now)


def week_view(now: datetime | None = None) -> dict:
    """This week as the page shows it: its goals, and, while it has none, the ones last week left open (`left`)."""
    now = _now(now)
    goals = week_goals(now.date())
    left = [] if goals else [g["text"] for g in week_goals(now.date() - timedelta(days=7)) if not g.get("done")]
    names = _ws_names() if goals else {}
    goals = [{**g, "workspace": _week_ws(g["text"], names)} for g in goals]  # the workspace its `#` names, or ""
    return {"week": week_key(now.date()), "goals": goals, "left": left}


# ------------------------------------------------------------------- what Swim finds out by itself

def _today(stamp: str, now: datetime) -> bool:
    try:
        return dashboard._at(stamp).astimezone(now.tzinfo).date() == now.date()
    except (TypeError, ValueError):
        return False


def _mailed(pids: list[str], now: datetime) -> list[str]:
    """The people of `pids` the owner wrote to today: a mail Swim holds, or an interaction logged in People."""
    if not pids:
        return []
    out = set()
    try:
        for i in people.interactions():
            if i.get("channel") == "mail" and (i.get("date") or "")[:10] == now.date().isoformat():
                out |= set(pids) & set(i.get("people") or [])
        emails = {e.lower(): pid for pid in pids for e in people.get(pid).get("emails", [])}
        from . import mail
        folder = mail._accounts_dir()
        for path in folder.glob("*.json") if folder.is_dir() else []:
            held = mail._held_at(path)
            for m in held.get("messages", {}).values():
                if not m.get("me") or not _today(m.get("date", ""), now):
                    continue
                for x in m.get("to", []) + m.get("cc", []):
                    if (x.get("address") or "").lower() in emails:
                        out.add(emails[x["address"].lower()])
    except Exception as exc:  # what is found out is a help, never a failure
        print(f"[day] could not read the mail sent: {exc}", file=sys.stderr)
    return [people.get(pid)["name"] for pid in pids if pid in out]


def progress(g: dict, now: datetime | None = None) -> list[str]:
    """What Swim found out by itself about one goal: its task, its thread, mail sent to its people."""
    now = _now(now)
    out = []
    t = None
    if g.get("task"):
        try:
            t = records.get(g["workspace"], "task", g["task"])
        except KeyError:
            t = None
    if t:
        f = t["fields"]
        if f["status"] == "done":
            out.append("task done")
        elif f["status"] == "run":
            out.append("task under way")
        if f["thread"]:
            try:
                th = store.get_thread(g["workspace"], f["thread"])
                run = th.get("run") or {}
                if th.get("merged") and _today(th["merged"], now):
                    out.append("its thread merged")
                elif run.get("started") and not run.get("stopped"):
                    out.append("its thread is running")
                elif any(_today(m.get("time", ""), now) for m in th.get("messages") or []):
                    out.append("its thread moved today")
            except KeyError:
                pass
    for name in _mailed(g.get("people") or [], now):
        out.append(f"mail sent to {name}")
    return out


def view(now: datetime | None = None, on: str = "") -> dict:
    """Today as the page shows it: the goals, each with what Swim found out, and the check-ins. `on`: another day."""
    now = _now(now)
    r = record(_on(now, on))
    names = {w["id"]: w["name"] for w in store.workspaces()}
    homes = _homes(_on(now, on))  # a todo under no goal goes under the week's goal that names its workspace
    goals = [{**g, "goal": g.get("goal") or homes.get(g["workspace"], ""), "name": names.get(g["workspace"], g["workspace"]), "seen": progress(g, now),
              "who": [_name(p) for p in g["people"]], "times": _times(g)} for g in (r["fields"]["goals"] if r else [])]
    late = [{**u, "name": names.get(u["workspace"], u["workspace"])} for u in postponed(now)]
    return {"date": _on(now, on).isoformat(), "goals": goals, "checkins": r["fields"]["checkins"] if r else [],
            "review": r["fields"]["review"] if r else None, "carried": [] if goals else waiting(now), "unfinished": unfinished(now),
            "postponed": late, "week": week_view(now), "settings": settings()}


def _times(g: dict) -> int:
    """The times a goal's task was postponed before it came back on a day."""
    try:
        return records.get(g["workspace"], "task", g["task"])["fields"]["postponed"] if g["task"] else 0
    except KeyError:
        return 0


def _name(pid: str) -> str:
    try:
        return people.get(pid)["name"]
    except KeyError:
        return pid


# ------------------------------------------------------------------- what the page shows now

def _due_day(a: dict, now: datetime) -> bool:
    return a["goals"] and now.weekday() in a["days"]


def look(now: datetime | None = None, calling: bool = False) -> dict:
    """What the page shows now, asked every half minute while the owner is there: the morning box (`morning`),
    the take-over of the hour (`hour`), and words the guardian says out loud (`say`)."""
    now = _now(now)
    a = settings()
    seen = _seen(now.date())
    r = record(now.date())
    goals = r["fields"]["goals"] if r else []
    out = {"morning": False, "hour": None, "evening": False, "say": "", "hold": a["hold"]}
    if _due_day(a, now) and not goals:
        out["morning"] = _after(seen["skipped"], now, a["again"])
    hour = now.strftime("%H")
    wrapped = bool(goals and r["fields"]["review"])  # the day is wrapped: nothing more takes the screen or speaks
    if (a["hourly"] and goals and not wrapped and now.minute >= AT_MINUTE and hour not in seen["hours"]
            and not out["morning"]):
        out["hour"] = hour
    if (a["evening"] and goals and not wrapped and now.strftime("%H:%M") >= a["evening"] and not seen["working"]
            and not out["hour"] and _after(seen["evening_skipped"], now, a["again"])):
        out["evening"] = True
    if a["voice"] and goals and not wrapped and not calling and not any((out["morning"], out["hour"], out["evening"])) and not _meeting(now):
        out["say"] = _speak(now, a, seen, goals)
    return out


def _after(skipped: str, now: datetime, minutes: int) -> bool:
    """Whether a sheet skipped at `skipped` (or never) may come back now."""
    return not skipped or now - dashboard._at(skipped) >= timedelta(minutes=minutes)


def skip(now: datetime | None = None, what: str = "morning") -> dict:
    """A sheet put off: the morning box or the evening review comes back after `again` minutes; "working" (Keep working,
    on the evening review) keeps the review from coming back by itself today: the owner wraps from "My day"."""
    now = _now(now)
    if what == "working":
        return _note(now.date(), working=True)
    return _note(now.date(), **{"skipped" if what == "morning" else "evening_skipped": now.isoformat(timespec="seconds")})


def shown(hour: str, now: datetime | None = None) -> dict:
    """The take-over of this hour was shown: it does not come again before the next one."""
    now = _now(now)
    if not re.fullmatch(r"[0-2]\d", hour or ""):
        raise ValueError("an hour is written HH")
    seen = _seen(now.date())
    return _note(now.date(), hours=sorted({*seen["hours"], hour}))


# ------------------------------------------------------------------- the guardian's voice

def _meeting(now: datetime) -> bool:
    """Whether the owner is in a meeting with a place to join, now: the guardian keeps quiet."""
    try:
        from . import rings
        for e in rings._events():
            if e.get("allday") or e.get("declined") or not rings.join(e):
                continue
            if datetime.fromisoformat(e["start"]).astimezone() <= now < datetime.fromisoformat(e["end"]).astimezone():
                return True
    except Exception:
        return False
    return False


def drift(now: datetime, goals: list[dict]) -> tuple[int, int]:
    """Today's screen minutes on workspaces no goal is for, and in all (Zero, where the day is kept, counts in neither)."""
    screen = store.read_json(dashboard._screen(now.date()), {}) or {}
    mine = {g["workspace"] for g in goals}
    total = sum(len(m) for w, m in screen.items() if w != "zero")
    away = sum(len(m) for w, m in screen.items() if w != "zero" and w not in mine)
    return away, total


def why(now: datetime, a: dict, goals: list[dict]) -> str:
    """Why the guardian would speak now, in plain words, or "" when there is no cause."""
    away, total = drift(now, goals)
    if total >= DRIFT_FROM and away * 100 >= a["drift"] * total:
        return (f"{round(away * 100 / total)} % of your screen time today went to workspaces none of today's goals "
                f"is for ({away} of {total} minutes).")
    if all(g["done"] for g in goals):
        return ""
    r = record(now.date())
    last = max([dashboard._at(r["created"]["at"]) if r else now,
                *(dashboard._at(g["done_at"]) for g in goals if g.get("done_at")),
                *(dashboard._at(c["at"]) for c in (r["fields"]["checkins"] if r else []) if c.get("done"))])
    if now - last >= STALL and not any(progress(g, now) for g in goals if not g["done"]):
        hours = int((now - last).total_seconds() // 3600)
        left = [g["text"] for g in goals if not g["done"]]
        return f"Nothing on today's list has moved for {hours} h. Still open: " + "; ".join(left) + "."
    return ""


def _step():
    import dspy  # takes seconds to import: only when the guardian speaks

    class GuardianSpeaks(dspy.Signature):
        """You are the owner's guardian in Swim, the tool they run their projects from. You speak to them out
        loud, unasked, because their day is drifting from the goals they set this morning. Say it in one or two
        short sentences, to be heard, not read: no lists, no markdown. Follow the owner's own instructions on how
        to speak to them, in their language and tone. Never scold."""
        instructions: str = dspy.InputField(desc="how the owner asked to be spoken to; may be empty")
        goals: str = dspy.InputField(desc="today's goals, done or not")
        cause: str = dspy.InputField(desc="why you speak now")
        words: str = dspy.OutputField(desc="what you say, one or two short sentences")

    return GuardianSpeaks


_writing: set[str] = set()


def _write(day: date, a: dict, goals: list[dict], cause: str) -> None:
    from . import steps
    listed = "\n".join(f"- [{'x' if g['done'] else ' '}] {g['text']} ({g['workspace']})" for g in goals)
    try:
        got = steps.run(_step(), store.workspace("zero"), MODEL, instructions=a["words"], goals=listed, cause=cause)
        words = " ".join(str(got.words).split())
    except Exception as exc:
        print(f"[day] the guardian's words could not be written: {exc}", file=sys.stderr)
        words = cause
    seen = _seen(day)
    _note(day, said=[*seen["said"], {"cause": cause, "words": words or cause, "at": ""}])
    _writing.discard(day.isoformat())


def _speak(now: datetime, a: dict, seen: dict, goals: list[dict]) -> str:
    """The words to say now, once they are written. A cause starts the writing in the background; the words are
    handed to the page at its next look, and the hour is then the guardian's."""
    if seen["spoke"] and now - dashboard._at(seen["spoke"]) < SPEAK_EVERY:
        return ""
    said = [dict(x) for x in seen["said"]]
    ready = next((x for x in said if not x["at"]), None)
    if ready:
        ready["at"] = now.isoformat(timespec="seconds")
        _note(now.date(), said=said, spoke=ready["at"])
        return ready["words"]
    cause = why(now, a, goals)
    key = now.date().isoformat()
    if cause and key not in _writing:
        _writing.add(key)
        threading.Thread(target=_write, args=(now.date(), a, goals, cause), daemon=True).start()
    return ""


# ------------------------------------------------------------------- what Zero's Main reads

NEXT_MAX = 8  # lines a list of the day gives Zero's Main at most: enough to choose from, never the whole backlog


def readiness(wid: str, t: dict, tasks: dict[str, dict]) -> tuple[int, str]:
    """How close a task is to being done or started, in words, and a rank (0 the closest): under way, its last
    subtasks left, nothing to wait on, waiting on one task under way, waiting on others. `tasks`: its workspace's, by id."""
    f = t["fields"]
    left = [tasks[b] for b in f["blocked_by"] if b in tasks and tasks[b]["fields"]["status"] != "done"]
    subs = [k for k in tasks.values() if k["fields"]["parent"] == t["id"] and not k["fields"]["plan"]]
    done = sum(k["fields"]["status"] == "done" for k in subs)
    words = []
    if subs:
        words.append(f"{done}/{len(subs)} subtasks done")
    if f["status"] == "block":
        words.append("blocked")
    if left:
        words.append("waits on " + ", ".join(f"{b['fields']['title']} ({b['fields']['status']})" for b in left))
    if f["thread"]:
        try:
            run = store.get_thread(wid, f["thread"]).get("run") or {}
            if run.get("started") and not run.get("stopped"):
                words.append("its thread is running")
        except KeyError:
            pass
    if f["status"] == "run":
        rank = 0
        words.insert(0, "under way")
    elif subs and done and len(subs) - done <= 1 and not left:
        rank = 0
    elif not left and f["status"] != "block":
        rank, words = 1, ["ready, nothing to wait on", *words]
    elif len(left) == 1 and left[0]["fields"]["status"] == "run":
        rank = 2  # almost ready: what it waits on is under way
    else:
        rank = 3
    return rank, "; ".join(words)


def next_up(now: datetime | None = None) -> dict:
    """What the owner could do next, from every workspace: today's goals, the tasks due today, the ones left from
    days before, and the closest to ready among the rest; each with how ready it is. No model: the facts Zero's Main
    picks from when the owner asks what to do now."""
    now = _now(now)
    today = now.date().isoformat()
    r = record(now.date())
    goals = r["fields"]["goals"] if r else []
    stars = {g["id"]: g["text"] for g in week_goals(now.date())}
    links = _links(now)
    taken = {g["task"] for g in goals if g["task"]}
    out = {"goals": [], "due": [], "late": [], "ready": []}
    for w in _slugs():
        every = {t["id"]: t for t in records.find(w, "task")}
        for t in every.values():
            f = t["fields"]
            if f["plan"] or f["kind"] != "task" or f["status"] == "done" or f["owner"] != "you":
                continue
            rank, how = readiness(w, t, every)
            star = stars.get(links.get(t["id"], ""), "")
            one = {"workspace": w, "task": t["id"], "title": f["title"], "due": f["due"] or "", "rank": rank, "how": how,
                   "week": star, "times": f["postponed"]}
            if t["id"] in taken:
                out["goals"].append(one)
            elif f["due"] == today:
                out["due"].append(one)
            elif f["due"] and f["due"] < today:
                out["late"].append(one)
            elif rank <= 2:
                out["ready"].append(one)
    out["late"].sort(key=lambda u: (u["rank"], u["due"]))
    out["ready"].sort(key=lambda u: (u["rank"], u["due"] or "9999", -u["times"]))
    out["due"].sort(key=lambda u: u["rank"])
    return out


def _next_line(u: dict) -> str:
    return (f"- #{u['workspace']} {u['title']} (task {u['task']}"
            + (f", due {u['due']}" if u["due"] else "") + (f", postponed {u['times']}×" if u["times"] else "")
            + (f", for the week's goal: {u['week']}" if u["week"] else "") + ")" + (f": {u['how']}" if u["how"] else ""))


def for_agent(wid: str, now: datetime | None = None) -> str:
    """The owner's day, for Zero's Main on each turn: the goals they set, the week's, where they stood on the hour,
    and what could come next (`next_up`), so "what is my next task today?" is answered from facts."""
    if wid != "zero":
        return ""
    now = _now(now)
    r = record(now.date())
    goals = r["fields"]["goals"] if r else []
    week = [f"- [{'x' if g['done'] else ' '}] {g['text']}" for g in week_goals(now.date())]
    nxt = next_up(now)
    how = {u["task"]: u["how"] for u in nxt["goals"]}
    stars = {g["id"]: g["text"] for g in week_goals(now.date())}
    lines = [f"- [{'x' if g['done'] else ' '}] {g['text']} (#{g['workspace']}, task {g['task']}"
             + (f", for the week's goal: {stars[g['goal']]}" if g.get("goal") in stars else "") + ")"
             + (f": {how[g['task']]}" if how.get(g["task"]) else "")
             for g in goals]
    checks = [f"- {c['at'][11:16]}: {c['text'] or '(no words)'}" + (f" (seen: {'; '.join(c['seen'])})" if c["seen"] else "")
              for c in (r["fields"]["checkins"][-6:] if r else [])]
    rv = r["fields"]["review"] if r else None
    said = ""
    if rv:
        texts = {g["id"]: g["text"] for g in goals}
        said = (f"\nEvening review, {rv['at'][11:16]}: {rv['text'] or '(no words)'}"
                + (f"\nCarried to {next_day(now).isoformat()}: " + "; ".join(texts[i] for i in rv["carry"] if i in texts) if rv["carry"] else "")
                + ("\nPostponed: " + "; ".join(texts[i] for i in rv.get("postpone") or [] if i in texts) if rv.get("postpone") else "")
                + ("\nLet go: " + "; ".join(texts[i] for i in rv["drop"] if i in texts) if rv["drop"] else ""))
    part = lambda title, us: (f"\n{title}:\n" + "\n".join(_next_line(u) for u in us[:NEXT_MAX])
                              + (f"\n- … and {len(us) - NEXT_MAX} more" if len(us) > NEXT_MAX else "")) if us else ""
    rest = (part("Due today, not among the goals", nxt["due"]) + part("Left from days before (past their due day)", nxt["late"])
            + part("Ready or almost, in the backlogs (closest first)", nxt["ready"]))
    if not (lines or week or rest or checks or said):
        return ""
    return (f"(From Swim, not the owner's words: the owner's day, {now.strftime('%A %Y-%m-%d %H:%M')}. Keep it in mind; "
            "help them get there. When they ask what to do next, pick one or two from these, from the facts here: today's "
            "goals still open first, then what is due today, then what was left from days before, favouring a task under way "
            "or ready (nothing to wait on) over one that waits; name the week's goal it serves and say why in a line. Read a "
            "task or its thread when you need more.)"
            + ("\nToday's goals:\n" + "\n".join(lines) if lines else "\nNo goals set for today.")
            + ("\nThis week's goals:\n" + "\n".join(week) if week else "")
            + rest + ("\nCheck-ins:\n" + "\n".join(checks) if checks else "") + said)
