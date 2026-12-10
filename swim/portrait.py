"""Portraits: what is known about a person, and the threads they came up in.

What we know is a few lines a step (steps.py) writes from all People holds about someone: their facts,
the owner's notes, the interactions logged, the subjects of the mail conversations with them
(directory.py) and the threads they came up in. An interaction says only what it was about and points to where
it happened (`cite`, sources.py): the step reads the passages of the newest ones, so what we know is a cache of
the sources, written again from them, and never a source itself. It is kept on the person (`known`) and written again a
little while after something new arrives, only when what it reads changed since. It is read where the
owner reads the person, and by agents; it never replaces the owner's notes.

When History writes a thread's entry (history.py), a second step reads the thread and names the people
linked to the workspace it was about, with one line each. Each line goes into that person's timeline as
an interaction (source `thread`), replaced when the entry is written again. The step only runs when one of
those people is named in the thread, so most threads cost nothing.
"""
from __future__ import annotations

import hashlib
import os
import sys
import threading

from pydantic import BaseModel

from . import directory, people, sources, steps, store

DELAY = 60  # seconds to wait after a change, so that several changes are read at once
LINES = 6  # lines of what we know, at most
ITEM = 400  # characters of one interaction that the model reads
ITEMS = 60  # interactions and conversations read, newest first
NAMED = 40  # people the mention step is shown at most
PASSAGES = 8  # newest interactions whose cited passages the step reads
PASSAGE = 1500  # characters of one passage it reads

_pending: set[str] = set()


# ------------------------------------------------------------------ what we know

def _step():
    import dspy  # takes seconds to import: only when a portrait is written

    class PersonToKnown(dspy.Signature):
        """Write what is known about one person the owner deals with: the brief the owner reads before
        getting in touch. Who they are, what they care about or need, where things stand with the owner,
        what was promised on either side and is still open. Only what the material says, nothing guessed,
        no praise, no dates unless they matter. Short plain lines, the most useful first. Keep the language
        the material is written in."""
        person: str = dspy.InputField(desc="their facts, then the owner's notes")
        timeline: str = dspy.InputField(desc="interactions and mail conversations with them, newest first")
        lines: list[str] = dspy.OutputField(desc=f"{LINES} lines at most; none when the material says nothing")

    return PersonToKnown


def material(pid: str) -> tuple[str, str]:
    """What the step reads: the person, and their timeline."""
    p = people.view(pid)
    facts = [f"{k}: {p[k]}" for k in ("name", "role", "company", "city") if p.get(k)] + \
        ([f"tags: {', '.join(p['tags'])}"] if p["tags"] else []) + ([f"notes:\n{p['notes']}"] if p["notes"].strip() else [])
    items, read = [], 0
    for i in p["interactions"]:  # newest first
        line = f"{i['date'][:10]} {i['channel']}: {i['summary'][:ITEM]}"
        for r in (i.get("cite") or []) if read < PASSAGES else []:
            if r.startswith("swim:"):
                try:
                    line += "\n  from the source: " + " ".join(sources.read("zero", r)["text"].split())[:PASSAGE]
                except sources.Unknown:  # gone: the line is still worth reading
                    pass
        read += bool(i.get("cite"))
        items.append((i["date"], line))
    items += [(c["date"], f"{c['date'][:10]} email: {c['subject'][:ITEM]} ({c['sent']} from the owner, {c['received']} from them)")
              for c in directory.conversations(p)]
    timeline = "\n".join(line for _, line in sorted(items, reverse=True)[:ITEMS])
    return "\n".join(facts), timeline


def write(pid: str) -> list[str] | None:
    """Write what we know about the person and keep it. None when nothing changed since the last time."""
    person, timeline = material(pid)
    mark = hashlib.sha1(f"{person}\n\n{timeline}".encode()).hexdigest()[:10]
    if (people.get(pid).get("known") or {}).get("mark") == mark:
        return None
    if not timeline and person.count("\n") < 1:  # a name alone: nothing to say
        lines = []
    else:
        got = steps.run(_step(), store.workspace("zero"), person=person, timeline=timeline or "(nothing yet)")
        lines = [" ".join(str(x).split()) for x in got.lines if str(x).strip()][:LINES]
    people.know(pid, lines, mark)
    return lines


def soon(pid: str) -> bool:
    """Write what we know about the person in a little while, in the background. Off under pytest,
    where `write` is called by hand. False when it is already on its way."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return False
    with store.lock:
        if pid in _pending:
            return False
        _pending.add(pid)

    def run() -> None:
        threading.Event().wait(DELAY)
        _pending.discard(pid)
        try:
            write(pid)
        except KeyError:  # deleted meanwhile
            pass
        except Exception as exc:  # written again at the next change
            print(f"swim: could not write what is known about {pid}: {exc}", file=sys.stderr)

    threading.Thread(target=run, daemon=True, name=f"portrait-{pid}").start()
    return True


# ------------------------------------------------------------------ threads

class Mention(BaseModel):
    person: str  # the id, as given
    line: str  # what the thread decided or did about them


def _mention_step():
    import dspy

    class ThreadToPeople(dspy.Signature):
        """Read a finished thread of work in a project, and the people of the owner's address book who
        are named in it. Pick the ones the thread was about or did something for (a follow-up, a deal,
        an email to write, a meeting to prepare, a fact learned about them), and for each write the line
        the owner wants in that person's timeline: what was decided, done or learned about them, in the
        past tense, one sentence. Leave out someone only named in passing."""
        thread: str = dspy.InputField(desc="the thread: its messages in order")
        people: str = dspy.InputField(desc="one per line: the id, then the name and what else is known")
        about: list[Mention] = dspy.OutputField(desc="the id exactly as given, and the line; none when the thread was about none of them")

    return ThreadToPeople


def named(wid: str, text: str) -> list[dict]:
    """The people linked to the workspace (all of them in Zero) whose name is in the text."""
    said = " " + people._plain(text) + " "
    out = []
    for p in people.everyone():
        if wid != "zero" and wid not in p["workspaces"]:
            continue
        words = [w for w in people._plain(p["name"]).split() if len(w) >= 3]
        if words and (f" {' '.join(words)} " in said or sum(f" {w} " in said for w in words) >= max(1, len(words) - 1)):
            out.append(p)
    return out[:NAMED]


def mentions(wid: str, tid: str, discussion: str) -> int:
    """Log one line in the timeline of each person the thread was about. Returns how many."""
    if not store.people_on(wid):
        return 0
    found = named(wid, discussion)
    lines: list[tuple[str, str]] = []
    if found:
        listing = "\n".join(f"{p['id']}: {p['name']}" + "".join(f", {p[k]}" for k in ("role", "company") if p[k]) for p in found)
        got = steps.run(_mention_step(), store.workspace(wid), thread=discussion, people=listing)
        ids = {p["id"] for p in found}
        lines = [(m.person, " ".join(m.line.split())) for m in got.about if m.person in ids and m.line.strip()]
    people.mentioned(wid, tid, lines)
    for pid, _ in lines:
        soon(pid)
    return len(lines)
