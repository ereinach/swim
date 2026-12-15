"""Access: which workspace may use what Zero connects.

Four kinds of thing are connected once, in Settings, and switched on workspace by workspace:

    account      an account on an outside service (composio.py), or a web session (sessions.py)
    connection   an MCP server (settings.py)
    key          a shared key, handed to agents as an environment variable (settings.py)
    browser      a profile of one of the owner's browsers, whose cookies go to the workspace's browser (cookiesync.py)

A workspace holds the ids it may use, one list per kind in its workspace.json (`accounts`, `connections`,
`keys`, `browsers`). This module is the one place that changes them, and the one that knows the rules:

    - An account connected from Settings is Zero's: shared, on wherever it is ticked.
    - An account connected from a workspace's Preferences is that workspace's own (its `home`): no other
      may tick it. So is a web session signed in to in a workspace's own browser, which is always on there.
    - Zero's web session is always on in Zero; a workspace signed in to that service itself keeps its own.
    - A recorder (calls.py) is personal: Zero reads its calls, and it is ticked nowhere.
    - An account that does not work is not ticked until it is signed in to again.
    - The Composio key is never given to an agent.

`table` says, for every thing and every workspace, whether it is on and why it cannot change: Settings draws
it as a grid, a workspace's Preferences as its own column (`web/access.js`). `grant` is the only write.
"""
from __future__ import annotations

import re

from . import calls, composio, cookiesync, sessions, settings, store

KINDS = {"account": "accounts", "connection": "connections", "key": "keys", "browser": "browsers"}  # kind -> the list in workspace.json
ZERO = "zero"
MAILERS = {"gmail", "googlemail", "outlook", "hotmail", "live", "yahoo", "icloud", "me", "proton", "protonmail", "pm"}


def held(ws: dict, kind: str) -> list[str]:
    """The ids of this kind ticked in a workspace, as kept."""
    return list(ws.get(KINDS[kind]) or [])


def identity(account: dict) -> str:
    """Whose an account is, to list the accounts of one identity together: "acme" for the label
    `@acme` or the address `me@acme.example`, "jdoe" for `jdoe@gmail.com`. The owner's label
    wins over the address; an account with neither has none."""
    alias, name = str(account.get("alias") or "").strip().lower(), str(account.get("name") or "").strip().lower()
    if account.get("web"):
        return ""
    text = alias.lstrip("@") if alias else name
    if re.fullmatch(r"[^@\s]+@[^@\s.]+(\.[^@\s]+)?", text):
        # An address, or a label typed as half of one ("jdoe@gmail"): the person for a public mailer, else the company.
        who, domain = text.split("@")
        first = domain.split(".")[0]
        return who if first in MAILERS else first
    return text.split(".")[0].strip() if alias else ""


def accounts() -> dict:
    """What Settings and Preferences list under Apps: composio.public, with Zero's web sessions and each
    workspace's own. Each account says its `home` (the workspace it belongs to, "zero" when shared), its
    `group` (identity) and whether it is `personal` (a recorder)."""
    got, homes, alive = composio.public(), composio.homes(), {w["id"] for w in store.workspaces()}
    out = []
    for a in got["accounts"] + sessions.accounts(everywhere=True):
        home = a.get("home") or homes.get(a["id"]) or ZERO
        out.append({**a, "home": home if home in alive else ZERO, "group": identity(a), "personal": a["app"] in calls.PROVIDERS})
    return {**got, "accounts": out}


def _things(kind: str, listed: dict | None = None) -> list[dict]:
    if kind == "account":
        return (listed or accounts())["accounts"]
    if kind == "connection":
        return settings.connections()
    if kind == "browser":
        return cookiesync.profiles()
    return [{"id": k["name"]} for k in settings.keys()]


def _name(wid: str) -> str:
    return store.workspace(wid).get("name") or wid


def _state(kind: str, thing: dict, ws: dict) -> tuple[bool, str, bool]:
    """(on, why, hard) for one thing in one workspace: whether it is on there, why its tick cannot change, and
    whether that holds both ways (`hard`) or only keeps it from being ticked."""
    wid, on = ws["id"], thing["id"] in held(ws, kind)
    if kind == "key":
        return (False, "Never given to an agent", True) if thing["id"] in settings.PRIVATE else (on, "", False)
    if kind in ("connection", "browser"):
        return on, "", False
    home = thing["home"]
    if thing.get("web"):
        if home != ZERO:
            return (True, f"Signed in to in {_name(wid)}'s own browser", True) if wid == home \
                else (False, f"Signed in to in {_name(home)}: it stays its own", True)
        if wid == ZERO:
            return True, "Zero's own sign-in", True
        if sessions.load(wid, thing["app"])["signed"]:
            return False, f"{_name(wid)} is signed in to it itself", True
        return on, "", False
    if home != wid and home != ZERO:
        return on, f"Connected from {_name(home)}: it stays its own", False
    if thing.get("personal"):
        return on, "A recorder is personal: Zero reads its calls, and no workspace ticks it", False
    if thing["status"] != "ACTIVE":
        return on, "Reconnect it first", False
    return on, "", False


def table(listed: dict | None = None) -> dict:
    """Every thing, by kind then id: the workspaces it is on in (`on`), and for each workspace where its tick
    cannot change, why (`locked`). A tick that is on and only softly locked may still be taken off. `listed`: what
    accounts() gave, when the caller has it already."""
    spaces, out = store.workspaces(), {}
    for kind, name in KINDS.items():
        rows = out[name] = {}
        for thing in _things(kind, listed):
            row = rows[thing["id"]] = {"on": [], "locked": {}}
            for ws in spaces:
                on, why, hard = _state(kind, thing, ws)
                if on:
                    row["on"].append(ws["id"])
                if why and (hard or not on):
                    row["locked"][ws["id"]] = why
    return out


def grant(wid: str, kind: str, ids: list[str], on: bool) -> dict:
    """Tick (or untick) things of one kind in a workspace: the only write to its lists. All of them or none:
    one that may not change says why (ValueError)."""
    if kind not in KINDS:
        raise ValueError("access is to an account, a connection, a key or a browser")
    with store.lock:
        ws, known = store.workspace(wid), {t["id"]: t for t in _things(kind)}
        if ws.get("under"):
            raise ValueError("a project takes its access from the workspace it is in: change it there, or graduate the project")
        change = []
        for i in dict.fromkeys(ids):
            if i not in known:
                if on:
                    raise ValueError(f"no such {kind}: {i}")
                change.append(i)  # a thing that is gone may always be unticked
                continue
            was, why, hard = _state(kind, known[i], ws)
            if why and was != on and (hard or on):
                raise ValueError(why)
            if not hard:  # what is on or off by itself is not kept in the list
                change.append(i)
        have = [i for i in held(ws, kind) if i not in change] + (change if on else [])
        return store.update_workspace(wid, {KINDS[kind]: have})
