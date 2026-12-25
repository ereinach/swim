"""The briefing: what is going on in each workspace, read in one call, for the owner asking Zero "what happened today?",
"what is waiting on me?" (the mobile app's first use), and for the page.

Per workspace: the threads an agent works on, those waiting on the owner (an approval, a block not answered, a step of
the plan blocked), those finished since a time, what is in focus (focus.py), the history written since (entries and
digests), the tasks due and the events coming, and the unread mail in focus. Made from what store, records, focus,
history and mail already keep, through their caches: no model call, nothing written. `GET /api/briefing` (routes/briefing.py).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from . import agent, focus, history, mail, permissions, records, series, store

ASKS = ("questions", "tradeoff", "confirm", "approve", "actions", "events", "contacts", "compare", "revise")  # blocks a reply waits on
PREVIEW = 160  # characters of a thread's last message
MOST = 12  # rows of one list per workspace; the rest are counted
DAYS = 7  # days ahead for the tasks due and the events coming
_AGO = re.compile(r"^(\d+)\s*([hd])$")


def since_of(text: str | None, now: datetime | None = None) -> datetime:
    """When the briefing starts: a day ("2026-11-21", from its midnight), a moment (ISO), or a span back ("24h", "3d").
    Nothing is the start of today."""
    now = now or datetime.now().astimezone()
    text = (text or "").strip()
    if not text:
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if m := _AGO.match(text):
        return now - timedelta(**{"hours" if m[2] == "h" else "days": int(m[1])})
    try:
        d = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("since: a day (2026-11-21), a moment (2026-11-21T09:00) or a span back (24h, 3d)") from None
    return d if d.tzinfo else d.astimezone()


def _at(stamp: str) -> datetime:
    try:
        d = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return d if d.tzinfo else d.astimezone()


def _asks(t: dict) -> list[str]:
    """What a thread waits on the owner for, in a few words each: none when it does not."""
    out = [f"approval: {a['tool']}" for a in permissions.pending(t)]
    last = t["messages"][-1] if t["messages"] else None
    if last and last["role"] == "agent":  # a block is answered by the owner's next message
        for k in ASKS:
            if last.get(k):
                out.append(f"confirm: {last[k]['action']}" if k == "confirm" and isinstance(last[k], dict) and last[k].get("action")
                           else k)
        if any(not (e.get("sent") or e.get("drafted")) for e in last.get("emails") or []):
            out.append("email to send")
        if any(not c.get("ok") for c in last.get("checks") or []):
            out.append("checks failed")
    if t.get("failed") and not t["failed"].get("auto"):
        out.append("error")
    if t.get("limit"):
        out.append("session limit")
    if t["needs_you"] and not out:
        out.append("an answer")
    return out


def _line(wid: str, t: dict, plan: list[dict]) -> dict:
    last = t["messages"][-1] if t["messages"] else None
    done = sum(1 for k in plan if k["status"] == "done")
    return {"id": t["id"], "title": t["title"], "ref": f"swim:thread/{wid}/{t['id']}", "updated": t["updated"],
            "who": agent.who(t), "unread": t["unread"], "activity": t.get("activity", "") if agent.running(t) else "",
            "last": f"{last['who']}: {' '.join(last['text'].split())[:PREVIEW]}" if last else "",
            "plan": f"{done}/{len(plan)}" if plan else "",
            "blocked": [k["title"] for k in plan if k["status"] == "block"]}


def _cut(rows: list, most: int = MOST) -> tuple[list, int]:
    return rows[:most], max(0, len(rows) - most)


def _digests(wid: str, start: date, today: date) -> list[dict]:
    """The digests written for the days since `start` and the weeks they fall in, newest first."""
    keys, d = [], today
    while d >= start and len(keys) < 31:
        keys.append(d.isoformat())
        d -= timedelta(days=1)
    keys += list(dict.fromkeys(history._week(date.fromisoformat(k)) for k in keys))
    out = []
    for key in keys:
        got = history._digest(wid, key)
        if got and got["lines"]:
            out.append({"period": key, "lines": got["lines"]})
    return out


def _mail(wid: str, ws: dict, picked: dict[str, str]) -> tuple[dict | None, dict[str, str]]:
    """The unread mail: how many in Primary, and the conversations in focus that are unread (None without a mailbox);
    and each conversation's subject, by its key."""
    if not mail.boxes(ws):
        return None, {}
    try:
        rows = mail.ready(wid) or []  # as last made: made again in the background when stale
        unread = mail.unread_count(wid, wait=False)
    except Exception:  # a mailbox that cannot be read: the rest of the briefing all the same
        return None, {}
    hot = [{"key": r["key"], "from": r["from"], "subject": r["subject"], "date": r["date"], "why": picked[r["key"]],
            "ref": f"swim:mail/{wid}/{r['key']}"} for r in rows if r["unread"] and r["key"] in picked]
    return {"unread": unread, "focus": hot}, {r["key"]: r["subject"] for r in rows}


def workspace(wid: str, since: datetime, now: datetime | None = None, days: int = DAYS) -> dict:
    """One workspace's briefing."""
    now = now or datetime.now().astimezone()
    ws = store.workspace(wid)
    every, plans, picked = store.list_threads(wid), records.plans(wid), focus.picked(wid)
    titles = {t["id"]: t for t in every}
    running, waiting, finished = [], [], []
    for t in every:
        if t["archived"] or t.get("quick") or t.get("hidden"):  # the quick bar's conversation is the one the owner is having
            continue
        plan = plans.get(t["id"]) or t.get("tasks") or []
        if agent.running(t):
            running.append(_line(wid, t, plan))
        elif asks := _asks(t):
            waiting.append({**_line(wid, t, plan), "asks": asks})
        elif _at(t["updated"]) >= since and t["messages"] and t["messages"][-1]["role"] == "agent":
            finished.append({**_line(wid, t, plan), "suggest_archive": t.get("suggest_archive") or ""})
    archived = [{"id": e["thread"], "title": e["title"], "at": e["at"], "ref": f"swim:thread/{wid}/{e['thread']}",
                 "entry": f"history/{e['thread']}.md", "summary": " ".join(e["text"].split())[:300]}
                for e in history.entries(wid) if e["state"] == "done" and _at(e["at"]) >= since]
    box, subjects = _mail(wid, ws, picked)
    in_focus = []
    for key, why in picked.items():
        t = titles.get(key)
        if t and not t["archived"]:
            in_focus.append({"id": key, "title": t["title"], "why": why, "ref": f"swim:thread/{wid}/{key}"})
        elif not t:
            in_focus.append({"id": key, "title": subjects.get(key, ""), "why": why, "ref": f"swim:mail/{wid}/{key}"})
    horizon, today = now + timedelta(days=days), now.date()
    tasks = sorted(({"id": r["id"], "title": f["title"], "due": f["due"], "owner": f["owner"], "status": f["status"],
                     "late": f["due"] < today.isoformat(), **({"thread": f["thread"]} if f["thread"] else {})}
                    for r in records.find(wid, "task") if (f := r["fields"]) and not f["plan"] and f["status"] != "done"
                    and f["due"] and f["due"] <= horizon.date().isoformat()), key=lambda x: x["due"])
    events = [{"id": e["id"], "title": e["title"], "at": e["next"], "owner": e["owner"], **({"repeats": e["says"]} if e["says"] else {})}
              for e in series.upcoming(wid, now) if records.when(e["next"]) <= horizon]
    out = {"id": wid, "num": ws["num"], "name": ws["name"]}
    for key, rows in (("running", running), ("waiting", waiting), ("finished", finished), ("archived", archived),
                      ("focus", in_focus), ("tasks", tasks), ("events", events)):
        out[key], more = _cut(rows)
        if more:
            out[f"{key}_more"] = more
    out["history"] = _digests(wid, since.date(), today)
    if box is not None:
        out["mail"] = box
    return out


def briefing(since: datetime, wids: list[str] | None = None, now: datetime | None = None, days: int = DAYS) -> dict:
    """Every workspace's briefing (or those of `wids`), Zero first, then by number."""
    now = now or datetime.now().astimezone()
    known = [w["id"] for w in store.workspaces()]
    if wids is not None:
        for w in wids:
            if w not in known:
                raise KeyError(w)
    chosen = [w for w in known if wids is None or w in wids]
    return {"since": since.isoformat(timespec="seconds"), "now": now.isoformat(timespec="seconds"), "days": days,
            "workspaces": [workspace(w, since, now, days) for w in chosen]}


def text(b: dict) -> str:
    """The briefing as short markdown, for an agent to read: one section per workspace with something to say."""
    out = [f"# Briefing since {b['since'][:16].replace('T', ' ')} (now {b['now'][:16].replace('T', ' ')})"]
    for w in b["workspaces"]:
        part = []

        def rows(name: str, items: list, line) -> None:
            if items:
                more = w.get(f"{name.split()[0].lower()}_more")
                part.append(f"{name}:")
                part.extend(f"- {line(x)}" for x in items)
                if more:
                    part.append(f"- and {more} more")

        link = lambda x: f"[{x['title'][:80]}]({x['ref']})"
        rows("Waiting on the owner", w["waiting"], lambda x: f"{link(x)}: {', '.join(x['asks'])}")
        rows("Running", w["running"], lambda x: f"{link(x)}" + (f" ({x['activity']})" if x["activity"] else "")
             + (f", plan {x['plan']}" if x["plan"] else ""))
        rows("Finished since", w["finished"], lambda x: f"{link(x)}: {x['last']}")
        rows("Archived since", w["archived"], lambda x: f"{link(x)}: {x['summary'][:200]}")
        rows("Focus", w["focus"], lambda x: f"[{x['title'][:80] or x['id']}]({x['ref']}): {x['why']}")
        rows("Tasks due", w["tasks"], lambda x: f"{x['title']} (due {x['due']}{', late' if x['late'] else ''}, {x['owner']})")
        rows("Events", w["events"], lambda x: f"{x['at'][:16].replace('T', ' ')} {x['title']} ({x['owner']})")
        mail_ = w.get("mail")
        if mail_ and (mail_["unread"] or mail_["focus"]):
            part.append(f"Mail: {mail_['unread']} unread in Primary")
            part.extend(f"- [{x['subject'][:80]}]({x['ref']}) from {x['from']}: {x['why']}" for x in mail_["focus"])
        for d in w["history"]:
            part.append(f"History {d['period']}: " + " ".join(d["lines"]))
        if part:
            out += ["", f"## {w['num']} {w['name']} (`{w['id']}`)", *part]
    return "\n".join(out) + ("\n\nNothing going on." if len(out) == 1 else "\n")
