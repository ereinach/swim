"""Actions: the changes an agent puts to the owner in an `actions` block (blocks.py), applied one click each.

A thread that comes from something the owner lived (a call, later a message) is mostly a list of these:
the owner reads them and clicks. Each kind is one entry of `KINDS`; adding a kind is adding an entry.

    task        a task in the backlog            title; due, note, owner, parent
    event       an event on the calendar         title; start, end, alert, owner, note
    knowledge   an edit to a knowledge file      title is the file; add (markdown added at the end, or at
                                                 the end of the section `under` names), or replace and
                                                 with (a passage changed)
    person      a person in People, linked to     title is their name; id (in People), note; with no id,
                the workspace                    someone new: company, role, emails too

Agents no longer propose `knowledge`: what a call or a message brings is pointed to from the index, by the agent
itself, with no click (sources.py). The kind stays so that replies written before still apply.

Tasks and events go through the records gate (records.py), which refuses what does not fit; the reason is
shown on the action, which can be tried again. What was made is kept on the action (`done`).
"""
from __future__ import annotations

from datetime import date

from . import people, records, store


class Refused(ValueError):
    """The action cannot be applied as written. The message is for the owner."""


def _task(wid: str, tid: str, a: dict) -> dict:
    f = {"title": a["title"], "note": a.get("note", ""), "origin": tid}
    for k in ("due", "owner", "parent"):
        if a.get(k):
            f[k] = a[k]
    try:
        r = records.create(wid, "task", f, by="you")
    except records.Refused as exc:
        raise Refused(str(exc)) from None
    return {"done": "task", "id": r["id"]}


def _event(wid: str, tid: str, a: dict) -> dict:
    f = {"title": a["title"], "start": a.get("start", ""), "note": a.get("note", ""), "thread": tid}
    if a.get("end"):
        f["end"] = a["end"]
    if a.get("owner"):
        f["owner"] = a["owner"]
    if "alert" in a:
        f["alert"] = None if a["alert"].strip().lower() in ("", "none", "null") else a["alert"]
    try:
        r = records.create(wid, "event", f, by="you")
    except records.Refused as exc:
        raise Refused(str(exc)) from None
    return {"done": "event", "id": r["id"]}


def _under(text: str, heading: str, add: str) -> str:
    """Text with `add` at the end of the section `heading` (a heading line as the file writes it, `## Pricing`),
    before the next heading of its level or above. A heading the file does not have is made at its end."""
    heading = heading.strip()
    lines = text.rstrip().splitlines()
    at = next((i for i, l in enumerate(lines) if l.strip() == heading), None)
    if at is None:
        return (text.rstrip() + "\n\n" if text.strip() else "") + heading + "\n\n" + add.strip() + "\n"
    level = len(heading) - len(heading.lstrip("#")) or 6
    end = next((j for j in range(at + 1, len(lines))
                if lines[j].startswith("#") and len(lines[j]) - len(lines[j].lstrip("#")) <= level), len(lines))
    before, after = "\n".join(lines[:end]).rstrip(), "\n".join(lines[end:])
    return before + "\n\n" + add.strip() + "\n" + ("\n" + after + "\n" if after else "")


def _knowledge(wid: str, tid: str, a: dict) -> dict:
    name = a["title"].strip().strip("`")
    try:
        old = store.read_knowledge(wid, name)
    except FileNotFoundError:
        old = ""
    if a.get("replace"):
        if a["replace"] not in old:
            raise Refused(f"the passage to change is no longer in {name}: it was edited since")
        new = old.replace(a["replace"], a.get("with", ""), 1)
    elif a.get("add") and a.get("under"):
        new = _under(old, a["under"], a["add"])
    elif a.get("add"):
        new = (old.rstrip() + "\n\n" if old.strip() else "") + a["add"].strip() + "\n"
    else:
        raise Refused("a knowledge action says what to add, or what to replace and with what")
    return {"done": "knowledge", "id": store.write_knowledge(wid, name, new)}


def _person(wid: str, tid: str, a: dict) -> dict:
    pid = a.get("id", "").strip()
    note = {"note": a["note"]} if a.get("note") else {}
    if not pid:  # someone new
        try:
            p = people.create({"name": a["title"], **{k: a[k] for k in ("company", "role", "emails") if a.get(k)}}, by="you")
        except people.Known as e:
            raise Refused("People may already have them: " + ", ".join(f"{q['name']} ({q['id']})" for q in e.people)
                          + ". Ask for the action again with their id") from None
        pid = p["id"]
    try:
        people.update(pid, {"link": wid, **note}, by="you")
    except KeyError:
        raise Refused(f"there is no person {pid!r} in People") from None
    return {"done": "person", "id": pid}


KINDS = {"task": _task, "event": _event, "knowledge": _knowledge, "person": _person}


def apply(wid: str, tid: str, message: int, item: int | None = None, kind: str | None = None) -> dict:
    """Apply one action of a message's block, or every one not applied yet (`item` None), of one kind
    only when `kind` is given (a group of the card). An action that is refused keeps why, and the others
    still go. Returns the thread."""
    t = store.get_thread(wid, tid)
    m = next((x for x in t["messages"] if x["id"] == message and x.get("actions")), None)
    if m is None:
        raise KeyError(message)
    picked = range(len(m["actions"])) if item is None else [item]
    results = {}
    for n in picked:
        a = m["actions"][n]
        if a.get("done") or (kind and a["kind"] != kind):
            continue
        try:
            results[n] = {**KINDS[a["kind"]](wid, tid, a), "error": "", "at": date.today().isoformat()}
        except (Refused, ValueError) as exc:
            results[n] = {"error": str(exc)[:300]}
    with store.lock:  # read again: the thread may have moved while the records were written
        t = store.get_thread(wid, tid)
        m = next(x for x in t["messages"] if x["id"] == message)
        for n, r in results.items():
            m["actions"][n].update(r)
        if all(a.get("done") or a.get("skipped") for a in m["actions"]):
            t["needs_you"] = False
        store.save_thread(t)
    store.commit(wid, f"Actions: {t['title']}")
    return t


def skip(wid: str, tid: str, message: int, item: int) -> dict:
    """Leave an action undone, on the owner's word."""
    with store.lock:
        t = store.get_thread(wid, tid)
        m = next((x for x in t["messages"] if x["id"] == message and x.get("actions")), None)
        if m is None:
            raise KeyError(message)
        m["actions"][item]["skipped"] = True
        if all(a.get("done") or a.get("skipped") for a in m["actions"]):
            t["needs_you"] = False
        store.save_thread(t)
    store.commit(wid, f"Actions: {t['title']}")
    return t
