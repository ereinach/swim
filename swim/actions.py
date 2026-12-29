"""Actions: the changes an agent puts to the owner in an `actions` block (blocks.py), applied one click each.

A thread that comes from something the owner lived (a call, later a message) is mostly a list of these:
the owner reads them and clicks. Each kind is one entry of `KINDS`; adding a kind is adding an entry.

    task        a task in the backlog            title; due, note, owner, parent
    change      a change to a task already there title is the task's, as the owner knows it; id; status,
                                                 note (a line added to its note), due, owner, parent,
                                                 blocked_by, or into (a duplicate merged into that task:
                                                 its note brought there, itself done, "Merged into <id>")
    event       an event on the calendar         title; start, end, alert, owner, note
    knowledge   an edit to a knowledge file      title is the file; add (markdown added at the end, or at
                                                 the end of the section `under` names), or replace and
                                                 with (a passage changed)
    person      a person in People, linked to     title is their name; id (in People), note; with no id,
                the workspace                    someone new: company, role, emails too
    principle   a rule every agent of the         title is the rule, as it will read; replace (the line of the
                workspace follows (doctrine.md)  principles it changes, as written there), source (a pointer to
                                                 where the owner said it, kept after the rule)
    lesson      a line a specialist or a skill   title is the line, as it will read; agent (a specialist's id:
                keeps (agents.teach)             a line of its cheatsheet) or skill (a library skill's id: a
                                                 line under its "Lessons"). Kept as a lesson (lessons.py), so
                                                 the agent's page undoes it

Agents no longer propose `knowledge`: what a call or a message brings is pointed to from the index, by the agent
itself, with no click (sources.py). The kind stays so that replies written before still apply.

Every action may say `do:`, the verb of its button ("Mark done", "Close duplicate"): the default the owner
can just click. Beside it the card has Discuss (the action put in the message box) and Skip. Whatever the
task's owner, a change is made by the owner's click (`by="you"`), never by the agent that proposed it.

Tasks and events go through the records gate (records.py), which refuses what does not fit; the reason is
shown on the action, which can be tried again. What was made is kept on the action (`done`).
"""
from __future__ import annotations

import re
from datetime import date

from . import agents, lessons, people, records, store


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


CHANGES = ("status", "due", "owner", "parent", "blocked_by")  # set as written; `note` and `into` add to what is there


def _change(wid: str, tid: str, a: dict) -> dict:
    rid = a.get("id", "").strip().strip("`")
    if not rid:
        raise Refused("a change says which task, with its id")
    try:
        was = records.get(wid, "task", rid)["fields"]
    except KeyError:
        raise Refused(f"there is no task {rid!r} in the backlog") from None
    f = {k: a[k].strip() for k in CHANGES if a.get(k, "").strip()}
    if "blocked_by" in f:
        f["blocked_by"] = [x.strip().strip("`") for x in re.split(r"[,\s]+", f["blocked_by"]) if x.strip().strip("`")]
    notes = [a["note"].strip()] if a.get("note", "").strip() else []
    into = a.get("into", "").strip().strip("`")
    if into:
        if into == rid:
            raise Refused("a task cannot be merged into itself")
        try:
            keep = records.get(wid, "task", into)["fields"]
        except KeyError:
            raise Refused(f"there is no task {into!r} to merge it into") from None
        if was["note"].strip() and was["note"].strip() not in keep["note"]:
            brought = (keep["note"].rstrip() + "\n\n" if keep["note"].strip() else "") + f"From {rid} ({was['title']}):\n\n" + was["note"].strip()
            try:
                records.update(wid, "task", into, {"note": brought}, by="you", commit=False)
            except records.Refused as exc:
                raise Refused(str(exc)) from None
        f["status"] = "done"
        notes.append(f"Merged into {into}")
    if notes:
        f["note"] = (was["note"].rstrip() + "\n\n" if was["note"].strip() else "") + "\n\n".join(notes)
    if not f:
        raise Refused("a change says what changes: status, note, due, owner, parent, blocked_by or into")
    try:
        records.update(wid, "task", rid, f, by="you")
    except records.Refused as exc:
        raise Refused(str(exc)) from None
    return {"done": "task", "id": rid}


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
    return {"done": "knowledge", "id": store.write_knowledge(wid, name, new, thread=tid)}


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


def _principle(wid: str, tid: str, a: dict) -> dict:
    """A rule added to the workspace's principles, or one changed: what the owner corrected, so it holds in every thread."""
    rule = " ".join(a["title"].split()).strip().lstrip("-* ").strip()
    if not rule:
        raise Refused("a principle says the rule")
    src = a.get("source", "").strip().strip("<>`")
    line = f"- {rule}" + (f" ([said here]({src}))" if src else "")
    old = store.read_doctrine(wid) or store.DEFAULT_DOCTRINE
    was = " ".join(a.get("replace", "").split()).strip().lstrip("-* ").strip()
    if was:
        lines = old.splitlines()
        at = next((i for i, l in enumerate(lines) if was in " ".join(l.split())), None)
        if at is None:
            raise Refused("the principle to change is no longer in the principles: it was edited since")
        lines[at] = line
        new = "\n".join(lines).rstrip() + "\n"
    elif rule in old:
        raise Refused("the principles already say it")
    else:
        new = old.rstrip() + "\n" + line + "\n"
    store.write_doctrine(wid, new, thread=tid)
    return {"done": "principle", "id": ""}


def _lesson(wid: str, tid: str, a: dict) -> dict:
    """A line for a specialist's cheatsheet or a skill: what repeated across threads (friction.py), read the next time."""
    line = " ".join(a["title"].split()).strip().lstrip("-* ").strip()
    aid, sid = a.get("agent", "").strip().strip("`"), a.get("skill", "").strip().strip("`")
    if not line or not (aid or sid):
        raise Refused("a lesson says the line, and the agent or the skill it is for")
    try:
        files, commits = agents.teach(wid, line, aid, sid)
    except (KeyError, ValueError) as exc:
        raise Refused(f"there is no {'skill' if sid else 'agent'} {exc.args[0]!r} here" if isinstance(exc, KeyError) else str(exc)) from None
    if aid and commits:
        lessons.add(wid, aid, line, files, commits, tid)
    return {"done": "lesson", "id": sid or aid}


KINDS = {"principle": _principle, "lesson": _lesson, "task": _task, "change": _change, "event": _event, "knowledge": _knowledge, "person": _person}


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
