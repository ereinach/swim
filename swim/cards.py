"""Cards an agent puts in its reply for the owner to edit or pick from, beside blocks.py's.

- `event`: a meeting to put on the calendar, edited in place, then added with a click (`events` on the message).
- `person`: someone the reply is about, added to People or linked to the workspace with a click (`contacts`);
  Swim says when People may have them already.
- `compare`: options side by side in a table, one row each, the owner sorts it and picks one (`compare`).
- `revise`: a text before and after, change by change; the owner accepts or turns down each (`revise`).

The last two are answered as a message, as a tradeoff is; the first two are applied here (`apply`). What was
made is kept on the card. A chart is a figure (web/figures.js), not a card. Standard library only, but for
People and the records, which apply them.
"""
from __future__ import annotations

import re

from datetime import datetime, timedelta

from . import actions, composio, mailboxes, people, store

EVENT_RE = re.compile(r"```event[ \t]*\n(.*?)```", re.S)
PERSON_RE = re.compile(r"```person[ \t]*\n(.*?)```", re.S)
COMPARE_RE = re.compile(r"```compare([^\n]*)\n(.*?)```", re.S)
REVISE_RE = re.compile(r"```revise([^\n]*)\n(.*?)```", re.S)
EVENT_HEADS = ("title", "start", "end", "where", "guests", "alert", "note")
PERSON_HEADS = ("name", "company", "role", "emails", "phones", "linkedin", "note")
RECOMMENDED = re.compile(r"\s*\((recommended)\)\s*$", re.I)


def _heads(block: str, names: tuple) -> dict:
    """`key: value` lines first; what follows a blank line is the note."""
    lines, got = block.strip("\n").splitlines(), {}
    while lines:
        m = re.match(r"^\s*(\w+)\s*:\s*(.*)$", lines[0])
        if not m or m.group(1).lower() not in names:
            break
        got[m.group(1).lower()] = m.group(2).strip()
        lines.pop(0)
    rest = "\n".join(lines).strip()
    if rest:
        got["note"] = (got.get("note", "") + "\n" + rest).strip()
    return got


def _cells(line: str) -> list[str]:
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def parse(text: str) -> tuple[str, dict]:
    """Every card of this module in a reply: (text without them, what to keep on the message)."""
    extra: dict = {}
    events = [e for e in (_heads(b, EVENT_HEADS) for b in EVENT_RE.findall(text)) if e.get("title")]
    if events:
        extra["events"] = [{k: e.get(k, "")[:3000 if k == "note" else 300] for k in EVENT_HEADS} for e in events]
    contacts = [p for p in (_heads(b, PERSON_HEADS) for b in PERSON_RE.findall(text)) if p.get("name")]
    if contacts:
        extra["contacts"] = [{k: p.get(k, "")[:2000 if k == "note" else 300] for k in PERSON_HEADS} for p in contacts]
    for title, body in COMPARE_RE.findall(text)[-1:]:
        rows = [_cells(l) for l in body.strip().splitlines() if "|" in l and not re.match(r"^\s*\|?\s*:?-+", l)]
        if len(rows) > 1:
            head, rows = rows[0], rows[1:]
            extra["compare"] = {"title": " ".join(title.split())[:200], "head": head[:12],
                                "rows": [{"cells": r[:len(head)] + [""] * (len(head) - len(r)), "recommended": bool(RECOMMENDED.search(r[0]))}
                                         for r in rows[:30]]}
            for r in extra["compare"]["rows"]:
                r["cells"][0] = RECOMMENDED.sub("", r["cells"][0])
    for title, body in REVISE_RE.findall(text)[-1:]:
        parts, mode, before, after, same = [], "", [], [], []
        for line in body.split("\n"):
            mark = line.strip()
            if mark == "<<<" and mode == "":
                if "\n".join(same).strip():
                    parts.append({"same": "\n".join(same).strip("\n")})
                same, before, after, mode = [], [], [], "before"
            elif mark == "===" and mode == "before":
                mode = "after"
            elif mark == ">>>" and mode == "after":
                parts.append({"before": "\n".join(before), "after": "\n".join(after)})
                mode = ""
            else:
                (before if mode == "before" else after if mode == "after" else same).append(line)
        if "\n".join(same).strip():
            parts.append({"same": "\n".join(same).strip("\n")})
        if any("before" in p for p in parts):
            extra["revise"] = {"title": " ".join(title.split())[:200], "parts": parts[:200]}
    for rx in (EVENT_RE, PERSON_RE, COMPARE_RE, REVISE_RE):
        text = rx.sub("", text)
    return (text.strip() if extra else text), extra


def known(contacts: list[dict]) -> list[dict]:
    """Each contact with who in People it may be already (`known`), to link instead of adding someone twice."""
    for c in contacts:
        try:
            maybe = people._maybe(people._clean(_person(c)))
        except Exception:
            maybe = []
        c["known"] = [{"id": p["id"], "name": p["name"], "company": p.get("company", "")} for p in maybe[:3]]
    return contacts


def _person(c: dict) -> dict:
    return {"name": c["name"], "company": c.get("company", ""), "role": c.get("role", ""),
            "emails": [a.strip() for a in re.split(r"[,;\s]+", c.get("emails", "")) if "@" in a],
            "links": [c["linkedin"]] if c.get("linkedin") else []}


def calendar(wid: str) -> str:
    """The Google Calendar account ticked in the workspace, where the owner's events go; "" when there is none."""
    return (composio.scope(store.workspace(wid)).get("googlecalendar") or [""])[0]


def google(account: str, c: dict) -> dict:
    """An event card put on the owner's Google Calendar, its alerts left to it. The times go with this computer's
    offset; the guests' addresses are added to it without an invitation sent (the owner sends one from Google if they
    wish), their names go in the description. No Meet link is made."""
    try:
        start = datetime.fromisoformat(c.get("start", "")).astimezone()
    except ValueError:
        raise actions.Refused("start: say when it starts, YYYY-MM-DDTHH:MM, or a day") from None
    allday = "T" not in c.get("start", "")
    try:
        end = datetime.fromisoformat(c["end"]).astimezone() if c.get("end") else None
    except ValueError:
        raise actions.Refused("end: YYYY-MM-DDTHH:MM") from None
    if end and end <= start:
        raise actions.Refused("end: an event ends after it starts")
    guests = c.get("guests", "")
    note = "\n".join(x for x in (guests and f"With: {guests}", c.get("note")) if x)
    args = {"summary": c["title"], "description": note, "location": c.get("where", ""), "calendar_id": "primary",
            "attendees": [a for a in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", guests)], "send_updates": "none",
            "create_meeting_room": False}
    if allday:
        args |= {"start_date": start.date().isoformat(), "end_date": ((end or start).date() + timedelta(days=1)).isoformat()}
    else:
        args |= {"start_datetime": start.isoformat(timespec="seconds"),
                 "end_datetime": (end or start + timedelta(hours=1)).isoformat(timespec="seconds")}
    try:
        got = mailboxes._run("GOOGLECALENDAR_CREATE_EVENT", account, args)
    except mailboxes.Error as exc:
        raise actions.Refused(str(exc)) from None
    got = got.get("response_data") if isinstance(got.get("response_data"), dict) else got
    return {"done": "google", "id": str(got.get("id") or ""), "link": str(got.get("htmlLink") or "")}


def apply(wid: str, tid: str, message: int, kind: str, item: int, do: str, fields: dict, pid: str = "") -> dict:
    """The owner's click on an event or a person card. Returns the thread.

    An event is added to the calendar as edited (`add`). A person is added to People (`add`; `new` adds them
    even when People may have them), or the one People has is linked to the workspace (`link`, `pid`)."""
    key = {"event": "events", "person": "contacts"}.get(kind)
    if not key:
        raise ValueError("Say event or person.")
    t = store.get_thread(wid, tid)
    m = next((x for x in t["messages"] if x["id"] == message and x.get(key)), None)
    if m is None or not 0 <= item < len(m[key]):
        raise KeyError(message)
    c = {**m[key][item], **{k: str(v) for k, v in fields.items() if k in (EVENT_HEADS if kind == "event" else PERSON_HEADS)}}
    if c.get("done"):
        raise ValueError("This one is done already.")
    if kind == "event" and calendar(wid):
        made = google(calendar(wid), c)
    elif kind == "event":
        note = "\n".join(x for x in (c.get("where") and f"Where: {c['where']}", c.get("guests") and f"With: {c['guests']}", c.get("note")) if x)
        made = actions._event(wid, tid, {"title": c["title"], "start": c.get("start", ""), "end": c.get("end", ""), "owner": "you",
                                         "note": note, **({"alert": c["alert"]} if c.get("alert") else {})})
    elif do == "link":
        made = actions._person(wid, tid, {"title": c["name"], "id": pid, "note": c.get("note", "")})
    else:
        if do == "new":
            p = people.create(_person(c), by="you", force=True)
            made = actions._person(wid, tid, {"title": c["name"], "id": p["id"], "note": c.get("note", "")})
        else:
            made = actions._person(wid, tid, {"title": c["name"], "company": c.get("company", ""), "role": c.get("role", ""),
                                              "emails": _person(c)["emails"], "note": c.get("note", "")})
    with store.lock:
        t = store.get_thread(wid, tid)
        m = next(x for x in t["messages"] if x["id"] == message)
        m[key][item] = {**c, **made, "at": store.now()}
        if all(x.get("done") for k in ("events", "contacts") for x in m.get(k) or []) and not any(m.get(k) for k in ("compare", "revise", "emails")):
            t["needs_you"] = False
        store.save_thread(t)
    return t
