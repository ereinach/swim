"""Mail by priority: the Inbox's panels, sorted by Zero instead of the mailbox's tabs.

Mail that shows in a workspace is in one of six panels, each with why in a line:

    urgent_important   Urgent & important: to do now, it moves one of the owner's goals or something due soon
    urgent             Urgent: soon, but it does not move what matters
    important          Important: it serves a goal or a task, no rush
    delegate           Delegate: someone else (a person, or an agent of Swim) could take it on
    info               Information: nothing to do, to read when there is time
    invoices           Invoices: an invoice, a bill, a receipt, a payment to make or received

The panel is said by Zero's one read of each new conversation (mailread.py), which follows the mail manifest (its
Priority section, the lessons) and reads the owner's goals of the week and the day and the open tasks. The owner moves
a conversation to another panel ("Move to"), with a few words or none: the move stays until a message comes, and is a
lesson in the manifest, which the next reads follow.

What is older than mailread.DAYS or not read yet is in Other. The owner's moves are kept per workspace in
`.swim/runs/mail/prio.json`, out of git.
"""
from __future__ import annotations

import os
import threading

from . import mail, mailread, store

CATS = ["urgent_important", "urgent", "important", "delegate", "info", "invoices"]
OTHER = "other"  # not sorted yet, or too old to be
TOP = {"urgent_important", "urgent", "important", "delegate"}  # what the rail's count of unread mail counts
lock = threading.RLock()


def _path(wid: str):
    return store.state_dir(wid) / "runs" / "mail" / "prio.json"


def load(wid: str) -> dict:
    return {"items": {}, "notes": [], "lessons": [], **(store.read_json(_path(wid)) or {})}


def _save(wid: str, state: dict) -> None:
    store.write_json(_path(wid), state)


def sorted_(wid: str) -> dict[str, dict]:
    """Each conversation sorted, by its Inbox key: Zero's read of it (mailread.panels: {cat, why, by "step", upto}),
    and over it the owner's moves ({cat, why, by "you", sig, at})."""
    return {**mailread.panels(wid), **{k: x for k, x in load(wid)["items"].items() if x.get("by") == "you"}}


def _sig(r: dict) -> str:
    """What changes when a message comes: its last date and its count."""
    return f"{r['date']}|{r['count']}"


def panel_of(r: dict, items: dict[str, dict]) -> tuple[str, str]:
    """A row's panel and why: the owner's move while no message came since, else Zero's read of it when it read the
    last message, else Other."""
    x = items.get(r["key"])
    if x and (x.get("sig") == _sig(r) if x.get("by") == "you" else x.get("upto", "") >= r["date"]):
        return x["cat"], x.get("why", "")
    return OTHER, ""


# What deserves the owner's attention at the top of the Home list ("For you"): someone waiting on them, ahead of the
# rest. A conversation whose last message is from a person (mail.person) and that Zero sorted urgent or important, or
# that is in focus, is "you"; one a machine sent and Zero sorted urgent (a build that failed, a card refused) is an
# "alert", folded apart under the people. Archived mail is neither.
YOU = {"urgent_important", "urgent", "important"}
ALERT = {"urgent_important", "urgent"}


def attention(r: dict, focused: bool, own: set[str]) -> str:
    """"you", "alert" or "" for an Inbox row already given its panel."""
    if mail.person(r, own):
        return "you" if r["panel"] in YOU or focused else ""
    return "alert" if r["panel"] in ALERT else ""


# ------------------------------------------------------------------ the owner's moves

NAMES = {"urgent_important": "Urgent & important", "urgent": "Urgent", "important": "Important", "delegate": "Delegate",
         "info": "Information", "invoices": "Invoices", OTHER: "Other"}


def move(wid: str, ck: str, cat: str, text: str = "") -> dict:
    """The owner puts a conversation in another panel: kept until a message comes, and a lesson in the mail manifest
    that the next reads follow. Their why, sent after the move, completes that lesson."""
    if cat not in CATS:
        raise ValueError(f"no panel {cat!r}: one of {', '.join(CATS)}")
    row = next((r for r in mail.inbox(wid, snoozed=True) if r["key"] == ck), None) or next((r for r in mail.inbox(wid, archived=True) if r["key"] == ck), None)
    if not row:
        raise KeyError(ck)
    with lock:
        state = load(wid)
        was = panel_of(row, sorted_(wid))[0]
        mine = state["items"].get(ck) or {}
        before = mine.get("was", was) if mine.get("by") == "you" and mine.get("sig") == _sig(row) else was
        state["items"][ck] = {"cat": cat, "why": "You put it here", "by": "you", "sig": _sig(row), "at": store.now(), "was": before}
        _save(wid, state)
    said = " ".join(text.split())[:500]
    head = f"Mail like “{row['subject']}” from {row['from']}"
    if before != cat or said:
        line = f"{head} is {NAMES[cat]}" + (f", not {NAMES.get(before, before)}" if before != cat else "") + (f": {said}" if said else ".")
        mailread.lesson(line, then=head)
    return {"key": ck, "panel": cat}


# ------------------------------------------------------------------ the rail's count

_COUNT: dict[str, tuple] = {}  # the workspace -> (the rows' identity, the file's stat, the count)


def unread(wid: str, rows: list[dict]) -> int:
    """How many conversations of the pressing panels (TOP) are unread: the rail's number."""
    try:
        st = os.stat(_path(wid))
        stamp = ((st.st_mtime_ns, st.st_size), mailread.stamp(wid))
    except OSError:
        stamp = (None, mailread.stamp(wid))
    hit = _COUNT.get(wid)
    if hit and hit[0] is rows and hit[1] == stamp:
        return hit[2]
    items = sorted_(wid)
    n = sum(1 for r in rows if r["unread"] and panel_of(r, items)[0] in TOP) if items else 0
    _COUNT[wid] = (rows, stamp, n)
    return n
