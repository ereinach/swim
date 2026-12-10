"""The directory: people the owner already knows something about, to add to People in a click.

People holds only who the owner chose to keep, never every contact they have. The directory is where
the rest waits: the people of the address book not linked to the workspace yet, and everyone the owner
wrote to in the last two years from a mailbox ticked in it. Nobody in it is in a workspace's People
until the owner, or an agent, adds them; the panel's search and "Add person" look here as they type.

    zero/.swim/runs/directory/<account>.json      who the owner wrote to from one mailbox: each address,
                                                     its name, and the conversations they were in
    zero/.swim/runs/directory/people/<id>.json    what one person sent the owner, per mailbox

Under `runs/`, so mail is never committed. A mailbox is read when it is ticked in a workspace with
People on, when such a workspace is made, and then once a day, each time only from where it stopped.
A person's page shows each mail conversation with them as one line of their timeline: the ones the
owner wrote in come from the mailbox's file, the ones they started are asked for when the page is read
and the last ask is a day old. Swim fetches through Composio itself, with no model (mail.py).
"""
from __future__ import annotations

import os
import re
import sys
import threading
from datetime import datetime, timedelta

from . import composio, mail, people, store

DAYS = 730  # how far back the owner's sent mail is read
FRESH = 86400  # seconds before a mailbox, or a person's mail, is read again
KEPT = 40  # conversations kept per address
EVERY = 600  # seconds between two looks of the routine

_busy: set[str] = set()


def _dir():
    return store.state_dir("zero") / "runs" / "directory"


def _file(name: str):
    return _dir() / f"{re.sub(r'[^A-Za-z0-9_-]', '_', name)}.json"


def _book(acc: str) -> dict:
    return {"seen": "", "people": {}, **(store.read_json(_file(acc)) or {})}


def _mine(pid: str) -> dict:
    return {"emails": [], "seen": {}, "conversations": {}, **(store.read_json(_file(f"people/{pid}")) or {})}


def _own() -> dict[str, str]:
    """Each mailbox's own address."""
    return {a["id"]: a.get("name", "").lower() for a in composio.public()["accounts"]}


def _stale(seen: str, now: datetime) -> bool:
    return not seen or (now - datetime.fromisoformat(seen)).total_seconds() >= FRESH


def _keep(convs: dict, m: dict, own: str, way: str) -> None:
    """One message into its conversation: the newest date, its subject, how many each way."""
    c = convs.setdefault(m["thread"] or m["id"], {"subject": m["subject"], "date": m["date"], "sent": 0, "received": 0,
                                                    "url": m["url"].replace("{me}", own or "0")})
    if m["date"] > c["date"]:
        c["date"] = m["date"]
    c[way] += 1


def _newest(convs: dict) -> dict:
    return dict(sorted(convs.items(), key=lambda kv: kv[1]["date"], reverse=True)[:KEPT])


# ------------------------------------------------------------------ mailboxes

def sync(acc: str, app: str, now: datetime | None = None) -> int:
    """Read who the owner wrote to from one mailbox, since the last time. Returns how many messages."""
    now, own = now or datetime.now().astimezone(), _own().get(acc, "")
    book = _book(acc)
    since = datetime.fromisoformat(book["seen"]) - timedelta(hours=1) if book["seen"] else now - timedelta(days=DAYS)
    sent = mail.SERVICES[app].wrote(acc, since)
    with store.lock:
        book = _book(acc)
        for m in sent:
            for w in m.get("to", []) + m.get("cc", []):
                a = w["address"]
                if "@" not in a or a == own:
                    continue
                e = book["people"].setdefault(a, {"name": "", "conversations": {}})
                if w["name"] and w["name"].lower() != a and (not e["name"] or m["date"] >= e.get("named", "")):
                    e["name"], e["named"] = w["name"], m["date"]
                _keep(e["conversations"], m, own, "sent")
                e["conversations"] = _newest(e["conversations"])
        book["seen"] = now.isoformat(timespec="seconds")
        _dir().mkdir(parents=True, exist_ok=True)
        store.write_json(_file(acc), book)
    return len(sent)


def _boxes(wid: str) -> dict[str, str]:
    try:
        return {a: s for a, s in mail.boxes(store.workspace(wid)).items() if s in mail.EMAIL}  # not the web sessions
    except KeyError:
        return {}


def start(wid: str, force: bool = False) -> int:
    """Read, in the background, the workspace's mailboxes that are due. Returns how many were started."""
    if not store.people_on(wid):
        return 0
    now, started = datetime.now().astimezone(), 0
    for acc, app in _boxes(wid).items():
        with store.lock:
            if acc in _busy or not (force or _stale(_book(acc)["seen"], now)):
                continue
            _busy.add(acc)

        def work(acc=acc, app=app) -> None:
            try:
                sync(acc, app)
            except Exception as exc:  # tried again at the routine's next look
                print(f"Directory of {acc}: {' '.join(str(exc).split())[:300]}", file=sys.stderr)
            finally:
                _busy.discard(acc)

        threading.Thread(target=work, daemon=True, name=f"directory-{acc}").start()
        started += 1
    return started


def routine(every: int = EVERY) -> threading.Event | None:
    """Every ten minutes, read the mailboxes of the workspaces with People that were not read today, so a
    mailbox connected or ticked later is read too. Off under pytest. Set the event to stop."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return None
    stop = threading.Event()

    def look() -> None:
        wait = 30
        while not stop.wait(wait):
            wait = every
            for ws in store.workspaces():
                try:
                    start(ws["id"])
                except Exception as exc:
                    print(f"Directory of {ws['id']} was not read: {exc}", file=sys.stderr)

    threading.Thread(target=look, daemon=True, name="directory-routine").start()
    return stop


# ------------------------------------------------------------------ suggestions

def _guess(address: str) -> str:
    """A name from an address with none: jean.dupont@ -> Jean Dupont."""
    return " ".join(w.capitalize() for w in re.split(r"[._+-]+", address.split("@")[0]) if w and not w.isdigit()) or address


def suggest(wid: str, q: str = "", limit: int = 12) -> dict:
    """Who could be added to the workspace's People: the address book's people not linked to it
    (only for a search), and the people the owner wrote to who are in no one's card yet, the ones
    written to most first. A search matches the start of a word of the name or the address."""
    words = people._plain(q).split()
    out = {"people": [], "mail": []}
    if words and wid != "zero":
        out["people"] = [p for p in people.find(q, limit=limit * 3)["people"] if wid not in p["workspaces"]][:limit]
    taken = {e.lower() for p in people.everyone() for e in p["emails"]}
    own = set(_own().values())
    found: dict[str, dict] = {}
    for acc in _boxes(wid):
        for a, e in _book(acc)["people"].items():
            if a in taken or a in own:
                continue
            f = found.setdefault(a, {"address": a, "name": "", "conversations": 0, "last": ""})
            f["name"] = f["name"] or e["name"]
            f["conversations"] += len(e["conversations"])
            f["last"] = max([f["last"], *(c["date"] for c in e["conversations"].values())])
    for f in found.values():
        f["name"] = f["name"] or _guess(f["address"])
    hay = lambda f: " " + people._plain(f["name"] + " " + f["address"].replace("@", " ").replace(".", " "))
    rows = [f for f in found.values() if all(" " + w in hay(f) for w in words)]
    out["mail"] = sorted(rows, key=lambda f: (f["conversations"], f["last"]), reverse=True)[:limit]
    return out


# ------------------------------------------------------------------ a person's mail

def _reach(p: dict) -> dict[str, str]:
    """The mailboxes a person's mail is read from: those of Zero and of the workspaces they are linked to."""
    out: dict[str, str] = {}
    for w in ["zero", *p["workspaces"]]:
        out.update(_boxes(w))
    return out


def conversations(p: dict) -> list[dict]:
    """Every mail conversation with the person, newest first: one line each."""
    emails = {e.lower() for e in p["emails"]}
    if not emails:
        return []
    mine, lines = _mine(p["id"]), {}
    for acc in _reach(p):
        for a in emails:
            for t, c in (_book(acc)["people"].get(a) or {}).get("conversations", {}).items():
                was = lines.get((acc, t))
                lines[(acc, t)] = {**c, "sent": c["sent"] + (was["sent"] if was else 0)}
        for t, c in mine["conversations"].get(acc, {}).items():
            was = lines.get((acc, t))
            lines[(acc, t)] = {**(was or c), "date": max(c["date"], was["date"]) if was else c["date"],
                               "sent": was["sent"] if was else 0, "received": c["received"]}
    return sorted(({**c, "account": acc, "thread": t} for (acc, t), c in lines.items()), key=lambda c: c["date"], reverse=True)


def received(pid: str, now: datetime | None = None) -> int:
    """Ask each mailbox what the person sent the owner since the last ask. Returns how many messages came."""
    now, p, own = now or datetime.now().astimezone(), people.get(pid), _own()
    emails = sorted(e.lower() for e in p["emails"])
    mine = _mine(pid)
    if mine["emails"] != emails:  # another address: everything is asked for again
        mine = {"emails": emails, "seen": {}, "conversations": {}}
    got = 0
    for acc, app in _reach(p).items():
        seen = mine["seen"].get(acc)
        since = datetime.fromisoformat(seen) - timedelta(hours=1) if seen else now - timedelta(days=DAYS)
        convs = mine["conversations"].setdefault(acc, {})
        known = {c.get("last_id") for c in convs.values()}
        for a in emails:
            for m in mail.SERVICES[app].received(acc, a, since):
                if m["id"] in known:
                    continue
                _keep(convs, m, own.get(acc, ""), "received")
                convs[m["thread"] or m["id"]]["last_id"] = m["id"]
                got += 1
        mine["conversations"][acc] = _newest(convs)
        mine["seen"][acc] = now.isoformat(timespec="seconds")
    (_dir() / "people").mkdir(parents=True, exist_ok=True)
    store.write_json(_file(f"people/{pid}"), mine)
    return got


def look(pid: str) -> bool:
    """Ask, in the background, what the person sent the owner, when the last ask is a day old.
    Something new has "what we know" written again. False when nothing was started."""
    try:
        p = people.get(pid)
    except KeyError:
        return False
    now, mine = datetime.now().astimezone(), _mine(pid)
    due = [acc for acc in _reach(p) if _stale(mine["seen"].get(acc, ""), now)]
    if not p["emails"] or not (due or mine["emails"] != sorted(e.lower() for e in p["emails"])):
        return False
    with store.lock:
        if pid in _busy:
            return False
        _busy.add(pid)

    def work() -> None:
        try:
            if received(pid):
                from . import portrait
                portrait.soon(pid)
        except Exception as exc:
            print(f"Mail of {pid}: {' '.join(str(exc).split())[:300]}", file=sys.stderr)
        finally:
            _busy.discard(pid)

    threading.Thread(target=work, daemon=True, name=f"directory-{pid}").start()
    return True

