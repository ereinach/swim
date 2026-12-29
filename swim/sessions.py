"""Web sessions: services read through a sign-in in the desktop app's browser, where no API reaches.

LinkedIn's messages first: LinkedIn gives no API for a person's inbox. The desktop app (desktop/sessions.js)
reads them with the owner's own sign-in, the way linkedin.com does, read-only and paced like one person, and
hands them here. Without the desktop app there is nothing to read with: the web app alone says so.

Each workspace has its own browser profile, so a sign-in stays in the workspace it was made in. A waterfall,
like the apps (composio.py): a session signed in from Zero may be granted to other workspaces, ticked in their
Preferences (its account, `web:<service>:zero`, in the workspace's `accounts`); a session signed in from another
workspace is its own and is never offered to anyone else. To share it, sign in from Zero.

A session is read once, where it was signed in, and kept there:

    <home>/.swim/runs/sessions/<service>.json    who is signed in, whether it is read, the last read and its
                                                   error, the conversations and messages of the last 90 days

Replies: a draft is kept on its conversation (`drafts`), written by the owner or by an agent. Only the owner's
Send, confirmed, puts it in the outbox (`outbox`); the desktop app sends it at its next look, through the sign-in
the conversation was read with, and says how it went. An agent never sends.

A session may be for browsing only (`reads` False in SERVICES: Facebook): signed in to and shared like the others, so
the workspace's browser and its agent open the service's pages as the owner, with nothing read into the Inbox.

A local session (`local` in SERVICES: WhatsApp, read from WhatsApp Desktop's own database on the Mac) has no
sign-in and no browser: it is the Mac's, so it is Zero's alone, read once the owner switched it on (never just because
the app is there), and granted to other workspaces by their ticks. `signed` then says the app was found. A reply opens
WhatsApp at its chat with the text typed in: the owner presses Enter there.

Under `runs/`, never committed. The Inbox shows them as mail (mail.py, `Session`): each workspace that reads
the account, its home or granted, gets the conversations the router lets in (routing.py).
"""
from __future__ import annotations

import copy
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import store

SERVICES = {
    "linkedin": {"name": "LinkedIn", "domains": [".linkedin.com", "www.linkedin.com", "linkedin.com"],
                 "signin": "https://www.linkedin.com/login", "label": "LINKEDIN"},
    "whatsapp": {"name": "WhatsApp", "domains": [], "signin": "", "label": "WHATSAPP", "local": True},
    "x": {"name": "X", "domains": [".x.com", "x.com"], "signin": "https://x.com/i/flow/login", "label": "X"},
    "instagram": {"name": "Instagram", "domains": [".instagram.com", "www.instagram.com", "instagram.com"],
                  "signin": "https://www.instagram.com/accounts/login/", "label": "INSTAGRAM"},
    # Signed in to for browsing only: its pages are open to the workspace's browser and its agent (the pilot), with the
    # owner's sign-in, and nothing is read into the Inbox yet (Messenger's chats are end-to-end encrypted: a reader of
    # the page as drawn is its own piece of work).
    "facebook": {"name": "Facebook", "domains": [".facebook.com", "www.facebook.com", "facebook.com"],
                 "signin": "https://www.facebook.com/login/", "label": "FACEBOOK", "reads": False},
}
DAYS = 90  # days of messages kept
HOME = "zero"  # the only workspace whose sessions may be granted to others


class Error(ValueError):
    pass


def account(home: str, service: str) -> str:
    return f"web:{service}:{home}"


def parse(acc: str) -> tuple[str, str]:
    """(service, home) of a session's account, or KeyError when it is not one."""
    parts = str(acc).split(":")
    if len(parts) != 3 or parts[0] != "web" or parts[1] not in SERVICES:
        raise KeyError(acc)
    return parts[1], parts[2]


def _path(home: str, service: str):
    return store.state_dir(home) / "runs" / "sessions" / f"{service}.json"


def _at(ws: dict, service: str) -> str:
    """_path() from a workspace as store.workspaces() lists it: what plan() asks for every workspace, every minute."""
    return os.path.join(ws["path"], ".swim", "runs", "sessions", f"{service}.json")


def _blank() -> dict:
    return {"on": False, "signed": False, "me": {}, "seen": "", "error": "", "pushback": False, "now": False,
            "conversations": {}, "messages": {}, "drafts": {}, "outbox": [], "signout": False}


def load(home: str, service: str) -> dict:
    if service not in SERVICES:
        raise KeyError(service)
    try:
        return {**_blank(), **(store.read_json(_path(home, service)) or {})}
    except KeyError:  # a workspace removed meanwhile
        return _blank()


BIG = ("conversations", "messages", "drafts")  # what a session holds that is large: head() leaves it out
_HEADS: dict[str, tuple] = {}  # a session's file -> (its stat, its head)


def head(home: str, service: str) -> dict:
    """A session's small fields (signed, on, me, the outbox…) and how many conversations and messages it holds, without
    copying the rest: what Settings, the rail and the desktop app ask at every refresh, dozens of times, while the
    whole file is hundreds of kilobytes. Kept while the file's stat is the same. A copy: the caller may change it."""
    return copy.deepcopy(_head(home, service))


def _head(home: str, service: str, p: str = "") -> dict:
    """head() as kept, shared: read it, never change it. `p`, the file's path when the caller has it (plan)."""
    try:
        p = p or str(_path(home, service))
    except KeyError:  # a workspace removed meanwhile
        return {k: v for k, v in _blank().items() if k not in BIG} | {"counts": {k: 0 for k in BIG}}
    try:
        st = os.stat(p)
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        stamp = None
    hit = _HEADS.get(p)
    if not hit or hit[0] != stamp or (stamp and time.time_ns() - stamp[0] < store.RACY):  # no file: kept as blank too
        s = {**_blank(), **(store.read_json(Path(p)) or {})}
        hit = _HEADS[p] = (stamp, {**{k: v for k, v in s.items() if k not in BIG}, "counts": {k: len(s[k]) for k in BIG}})
    return hit[1]


def _save(home: str, service: str, data: dict) -> None:
    p = _path(home, service)
    p.parent.mkdir(parents=True, exist_ok=True)
    store.write_json(p, data)


def live(home: str, service: str) -> bool:
    """Whether a session is signed in and switched on: read, and offered where it may be."""
    s = _head(home, service)  # two flags read: no copy (it is asked dozens of times a refresh)
    return bool(s["signed"] and s["on"])


def boxes(ws: dict) -> dict[str, str]:
    """The sessions a workspace reads, account -> service: its own, and Zero's that it ticked."""
    out = {}
    for service in SERVICES:
        if live(ws["id"], service):
            out[account(ws["id"], service)] = service
        elif ws["id"] != HOME and account(HOME, service) in (ws.get("accounts") or []) and live(HOME, service):
            out[account(HOME, service)] = service
    return out


def readers(acc: str) -> list[str]:
    """The workspaces that read a session's account: its home first, then those granted it."""
    service, home = parse(acc)
    out = [home] if live(home, service) else []
    if home == HOME:
        out += [w["id"] for w in store.workspaces() if w["id"] != HOME and boxes(w).get(acc)]
    return out


# ------------------------------------------------------------------ the desktop app

def plan() -> dict:
    """What the desktop app does, per workspace profile: the services to read there, those whose sign-in is
    Zero's copy (granted), and what it last said of each sign-in."""
    out = {}
    every = store.workspaces()
    zero = next((w for w in every if w["id"] == HOME), None)
    for w in every:
        p = {"read": [], "copy": [], "signed": {}, "now": [], "send": {}, "signout": []}
        for service, info in SERVICES.items():
            if info.get("local") and w["id"] != HOME:
                continue  # the Mac's own app: read in Zero, granted by ticks, nothing to copy
            s = _head(w["id"], service, _at(w, service))  # read only: no copy, no path asked of the store (every minute)
            if s["signout"]:
                p["signout"].append(service)
            p["signed"][service] = s["signed"]
            granted = w["id"] != HOME and account(HOME, service) in (w.get("accounts") or []) and bool(zero) and _head(HOME, service, _at(zero, service))["signed"]
            if granted and not s["signed"]:
                p["copy"].append(service)
            elif s["on"] and info.get("reads", True):
                p["read"].append(service)
                if s["now"]:
                    p["now"].append(service)
                waiting = [{"id": o["id"], "conversation": o["conversation"], "text": o["text"]} for o in s["outbox"] if o["state"] == "waiting"]
                if waiting and s["signed"]:
                    p["send"][service] = waiting
        out[w["id"]] = p
    return {"services": {k: {"domains": v["domains"], "local": bool(v.get("local")), "reads": v.get("reads", True)}
                         for k, v in SERVICES.items()}, "profiles": out}


def report(home: str, service: str, signed: bool, error: str = "", pushback: bool = False) -> dict:
    """What the desktop app saw of a sign-in: signed in or out, and why a read failed. Signing in turns the
    session on and reads it at once: the sign-in is the owner's go. A Stop holds until the next sign-in."""
    with store.lock:
        s = load(home, service)
        if s["signout"]:   # removed: the desktop app signs it out, and says so
            if signed:
                return public_one(home, service)
            s["signout"] = False
        if signed and not s["signed"] and (s["on"] or not SERVICES[service].get("local")):
            s.update(on=True, now=True)  # a local app found is no go: only the owner's switch turns it on
        s.update(signed=bool(signed), error=" ".join(str(error or "").split())[:300], pushback=bool(pushback))
        if not signed:
            s["me"] = {}
        _save(home, service, s)
    return public_one(home, service)


def push(home: str, service: str, me: dict, conversations: list[dict], messages: list[dict]) -> tuple[int, bool]:
    """What a read brought: who is signed in, the conversations, the messages. Returns how many messages were new, and
    whether anything the Inbox shows changed (a conversation, a message, who is signed in): a look that brought the
    same as the last one (most of them) needs no fetch of the Inbox after it."""
    from . import people
    now = datetime.now().astimezone()
    old = (now - timedelta(days=DAYS)).isoformat()
    with store.lock:
        s, was = load(home, service), load(home, service)  # two copies (read_json's, cheaper than a deepcopy)
        me = {"urn": str(me.get("urn") or ""), "name": str(me.get("name") or ""), "url": people.profile(me.get("url") or "")}
        new = 0
        for c in conversations:
            if c.get("id"):
                s["conversations"][c["id"]] = {"id": c["id"], "url": str(c.get("url") or ""), "title": str(c.get("title") or ""),
                                               "last": _iso(c.get("last")), "unread": int(c.get("unread") or 0),
                                               "people": [_who(p) for p in c.get("people") or []]}
        for m in messages:
            if not m.get("id") or not m.get("conversation"):
                continue
            new += m["id"] not in s["messages"]
            s["messages"][m["id"]] = {"id": m["id"], "conversation": m["conversation"], "date": _iso(m.get("date")),
                                      "from": _who(m.get("from") or {}), "text": str(m.get("text") or "")[:20000],
                                      "me": bool(m.get("me")) or (bool(me["urn"]) and (m.get("from") or {}).get("urn") == me["urn"])}
        s["messages"] = {k: m for k, m in s["messages"].items() if m["date"] >= old}
        s["conversations"] = {k: c for k, c in s["conversations"].items() if c["last"] >= old}
        changed = (was["me"], was["signed"], was["conversations"], was["messages"]) != (me, True, s["conversations"], s["messages"])
        s.update(me=me, signed=True, seen=now.isoformat(timespec="seconds"), error="", pushback=False, now=False)
        _save(home, service, s)  # even when nothing changed: `seen` says when it was last read
    if new:
        from . import routing
        routing.soon(account(home, service))
    return new, changed


def _iso(v) -> str:
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone().isoformat(timespec="seconds")
    except ValueError:
        return ""


def _who(p: dict) -> dict:
    from . import people
    return {"urn": str(p.get("urn") or ""), "name": str(p.get("name") or ""), "url": people.profile(p.get("url") or ""),
            "headline": str(p.get("headline") or "")}


# ------------------------------------------------------------------ the owner

def switch(home: str, service: str, on: bool) -> dict:
    """Read a session, or stop reading it. Stopped, it is offered nowhere."""
    if on and SERVICES[service].get("local") and home != HOME:
        raise Error(f"{SERVICES[service]['name']} is read from the Mac's own app: connect it in Settings, then tick it here.")
    with store.lock:
        s = load(home, service)
        s["on"] = bool(on)
        _save(home, service, s)
    return public_one(home, service)


def remove(home: str, service: str) -> dict:
    """Remove a session: what was read is forgotten, and the desktop app signs out of it at its next look
    (`signout`, in the plan), so it is not turned on again by the sign-in still there."""
    with store.lock:
        load(home, service)
        _save(home, service, {**_blank(), "signout": True})
    return public_one(home, service)


def read_now(home: str, service: str) -> dict:
    with store.lock:
        s = load(home, service)
        if not s["on"]:
            raise Error("Switch reading on first.")
        s["now"] = True
        _save(home, service, s)
    return public_one(home, service)


def accounts(everywhere: bool = False) -> list[dict]:
    """Zero's sessions as Settings lists the apps (composio.public's shape), once connected: ticked in a
    workspace's Preferences like any other account. `web` marks them, with what the desktop app last said, and
    `home` the workspace signed in. `everywhere` adds each workspace's own, which stay its own."""
    homes = [HOME] + ([w["id"] for w in store.workspaces() if w["id"] != HOME] if everywhere else [])
    out = []
    for home in homes:
        for service, info in SERVICES.items():
            s = head(home, service)
            if not (s["on"] or s["signed"]):
                continue
            status = "ACTIVE" if s["on"] and s["signed"] else "OFF" if not s["on"] else "SIGNED_OUT"
            out.append({"id": account(home, service), "app": service, "alias": "", "name": s["me"].get("name", ""),
                        "status": status, "web": True, "home": home, "seen": s["seen"], "error": s["error"], "signin": info["signin"],
                        "reads": info.get("reads", True)})
    return out


def public_one(home: str, service: str) -> dict:
    s = head(home, service)
    return {"service": service, "name": SERVICES[service]["name"], "signin": SERVICES[service]["signin"],
            "reads": SERVICES[service].get("reads", True),
            "signed": s["signed"], "on": s["on"], "me": s["me"], "seen": s["seen"], "error": s["error"],
            "pushback": s["pushback"], "now": s["now"], "conversations": s["counts"]["conversations"], "messages": s["counts"]["messages"]}


def public(wid: str) -> dict:
    """What a workspace's Preferences show: its own sign-ins, and Zero's it may tick (or, in Zero, who has it)."""
    ws = store.workspace(wid)
    out = []
    for service, info in SERVICES.items():
        if info.get("local") and wid != HOME:
            continue  # the Mac's own: Zero's, ticked under Apps
        row = {"own": public_one(wid, service)}
        if wid == HOME:
            acc = account(HOME, service)
            row["granted_to"] = [{"id": w["id"], "name": w.get("name") or w["id"]} for w in store.workspaces()
                                 if w["id"] != HOME and acc in (w.get("accounts") or [])]
        else:
            row["zero"] = public_one(HOME, service)
            row["granted"] = account(HOME, service) in (ws.get("accounts") or [])
        out.append(row)
    return {"services": out}


# ------------------------------------------------------------------ the messages, for the Inbox and People

def conversation_of(acc: str, cid: str) -> dict:
    service, home = parse(acc)
    return load(home, service)["conversations"].get(cid) or {}


def messages(acc: str) -> list[dict]:
    """A session's messages, oldest first, as kept."""
    service, home = parse(acc)
    return sorted(load(home, service)["messages"].values(), key=lambda m: m["date"])


def me(acc: str) -> dict:
    service, home = parse(acc)
    return load(home, service)["me"]


# ------------------------------------------------------------------ replies

def draft(acc: str, cid: str, text: str, by: str = "you") -> dict:
    """Keep (or, empty, drop) the draft of a reply in a conversation. An agent may write one; never send it."""
    service, home = parse(acc)
    with store.lock:
        s = load(home, service)
        if cid not in s["conversations"]:
            raise KeyError(cid)
        if text.strip():
            s["drafts"][cid] = {"text": text.strip()[:8000], "by": by, "at": store.now()}
        else:
            s["drafts"].pop(cid, None)
        _save(home, service, s)
    return replies(acc, cid)


def send(acc: str, cid: str, text: str) -> dict:
    """The owner's confirmed Send: the reply goes to the outbox, which the desktop app sends at its next look."""
    import secrets
    service, home = parse(acc)
    text = text.strip()
    if not text:
        raise Error("Write the reply first.")
    with store.lock:
        s = load(home, service)
        if cid not in s["conversations"]:
            raise KeyError(cid)
        if not s["signed"]:
            raise Error("WhatsApp Desktop was not found on the Mac: open it there first." if SERVICES[service].get("local")
                        else f"Signed out of {SERVICES[service]['name']}: sign in again in the browser first.")
        s["outbox"].append({"id": secrets.token_hex(6), "conversation": cid, "text": text[:8000], "state": "waiting",
                            "at": store.now(), "error": ""})
        s["drafts"].pop(cid, None)
        s["now"] = s["on"]  # read again right after, so the reply shows in the conversation
        _save(home, service, s)
    return replies(acc, cid)


def sent(home: str, service: str, oid: str, ok: bool, error: str = "") -> dict:
    """What the desktop app says of a reply it tried to send. One that failed goes back to being a draft."""
    with store.lock:
        s = load(home, service)
        for o in s["outbox"]:
            if o["id"] == oid and o["state"] == "waiting":
                o.update(state="sent" if ok else "failed", error=" ".join(str(error or "").split())[:300], done=store.now())
                if not ok and o["conversation"] not in s["drafts"]:
                    s["drafts"][o["conversation"]] = {"text": o["text"], "by": "you", "at": store.now()}
        s["outbox"] = [o for o in s["outbox"] if o["state"] == "waiting"] + [o for o in s["outbox"] if o["state"] != "waiting"][-50:]
        _save(home, service, s)
    return {"ok": ok}


def replies(acc: str, cid: str) -> dict:
    """A conversation's draft, and its replies waiting or that failed lately."""
    service, home = parse(acc)
    s = load(home, service)
    return {"draft": s["drafts"].get(cid), "outbox": [o for o in s["outbox"] if o["conversation"] == cid and o["state"] != "sent"]}
