"""Mail triaged from the list: archive, read, unread, snooze and move, for one conversation or many, in one call.

The owner's click only (routes/mailbatch.py refuses an agent). The conversations are grouped by account, and each
account gets one call to its service where the service takes many at once (Gmail's batchModify, `archive_many`,
`mark_many`; Outlook's moves twenty at a time), else one call per conversation, one after the other, never in parallel.
The service goes first: an account that refuses changes nothing here, and its conversations come back as `failed`.
What is kept here is written once per account (mail._mark). A snooze is Swim's alone (mailsnooze.py): no service call.
"""
from __future__ import annotations

import sys

from . import chats, composio, mail, mailprio, mailread, mailsnooze, store

DO = ("archive", "unarchive", "read", "unread", "snooze", "unsnooze", "move")
MOST = 1000  # conversations in one call


def _convs(wid: str, keys: list[str]) -> dict[str, list[dict]]:
    """The messages of each conversation asked for, oldest first, in one pass over the box."""
    want, out = set(keys), {}
    for m in mail._box(wid)["messages"].values():
        ck = mail._conv(m)
        if ck in want:
            out.setdefault(ck, []).append(m)
    return {ck: sorted(ms, key=lambda m: m["date"]) for ck in keys if (ms := chats.only(wid, out.get(ck) or []))}


def _service(wid: str, do: str, convs: dict[str, list[dict]]) -> tuple[list[str], dict[str, str]]:
    """Archive, unarchive, read or unread on the mailboxes, one account at a time; then here, once per account."""
    mine, done, failed = mail.boxes(store.workspace(wid)), [], {}
    by: dict[str, dict[str, list[dict]]] = {}
    for ck, ms in convs.items():
        by.setdefault(ms[0]["account"], {})[ck] = ms
    for acc, cs in by.items():
        if acc not in mine:
            failed.update({ck: "This mailbox is no longer ticked in the workspace's Preferences." for ck in cs})
            continue
        svc, lists = mail.SERVICES[mine[acc]], list(cs.values())
        try:
            if do in ("archive", "unarchive"):
                if hasattr(svc, "archive_many"):
                    svc.archive_many(acc, lists, do == "unarchive")
                else:
                    for ms in lists:
                        svc.archive(acc, ms, do == "unarchive")
            elif hasattr(svc, "mark_many"):
                svc.mark_many(acc, lists, do == "read")
            else:
                for ms in lists:
                    svc.mark(acc, ms, do == "read")
        except (composio.Error, mail.Error) as exc:
            print(f"[mail] {wid}: {do} refused by {acc}: {exc}", file=sys.stderr)
            failed.update({ck: str(exc) for ck in cs})
            continue
        if do in ("archive", "unarchive"):
            mail._mark([m for ms in lists for m in ms], archived=do == "archive")
        elif do == "read":
            mail._mark([m for ms in lists for m in ms], read=True)
        else:
            mail._mark([ms[-1] for ms in lists], read=False)
        done += list(cs)
    return done, failed


def _move(wid: str, keys: list[str], cat: str) -> list[str]:
    """Many conversations put in a panel: prio.json written once, one lesson for the lot (mailprio.move, for many)."""
    if cat not in mailprio.CATS:
        raise ValueError(f"no panel {cat!r}: one of {', '.join(mailprio.CATS)}")
    rows = {r["key"]: r for r in mail.inbox(wid, snoozed=True) + mail.inbox(wid, archived=True) if r["key"] in set(keys)}
    if not rows:
        return []
    with mailprio.lock:
        state, items = mailprio.load(wid), mailprio.sorted_(wid)
        moved = []
        for ck, row in rows.items():
            was = mailprio.panel_of(row, items)[0]
            mine = state["items"].get(ck) or {}
            before = mine.get("was", was) if mine.get("by") == "you" and mine.get("sig") == mailprio._sig(row) else was
            state["items"][ck] = {"cat": cat, "why": "You put it here", "by": "you", "sig": mailprio._sig(row), "at": store.now(), "was": before}
            if before != cat:
                moved.append(row)
        mailprio._save(wid, state)
    if moved:
        named = "; ".join(f"“{r['subject']}” from {r['from']}" for r in moved[:5]) + (f" and {len(moved) - 5} more" if len(moved) > 5 else "")
        mailread.lesson(f"Mail like {named} is {mailprio.NAMES[cat]}.")
    return list(rows)


def run(wid: str, keys: list[str], do: str, until: str = "", panel: str = "") -> dict:
    """Do one thing to these conversations. Answers {done: [keys], failed: {key: why}}."""
    if do not in DO:
        raise ValueError(f"say one of {', '.join(DO)}")
    keys = list(dict.fromkeys(k for k in keys if k))[:MOST]
    if do == "unsnooze":
        mailsnooze.clear(wid, keys)
        return {"done": keys, "failed": {}}
    if do == "move":
        done = _move(wid, keys, panel)
        return {"done": done, "failed": {k: "no such conversation" for k in keys if k not in done}}
    if do == "snooze":
        rows = {r["key"]: r for r in mail.inbox(wid, snoozed=True) if r["key"] in set(keys)}
        mailsnooze.snooze(wid, rows, until)
        return {"done": list(rows), "failed": {k: "no such conversation in the inbox" for k in keys if k not in rows}}
    convs = _convs(wid, keys)
    done, failed = _service(wid, do, convs)
    failed.update({k: "no such conversation" for k in keys if k not in convs})
    if do == "archive":
        mailsnooze.clear(wid, done)
    elif do == "read":
        mailsnooze.clear(wid, done, due_only=True)
    return {"done": done, "failed": failed}
