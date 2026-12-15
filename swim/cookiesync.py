"""Browser profiles synced: the owner's own browsers (Chrome, Firefox, Edge…) lending their sign-ins to Swim's.

The owner picks one of their browsers and one of its profiles in Access (`web/access.js`), and clicks Sync. From
then on the desktop app (`desktop/cookies.js`) reads that profile's cookies on the computer it runs on, and puts
them in the browser of every workspace whose column is ticked: a site the owner is signed in to in Chrome is signed
in to there too, for the pane and for an agent acting in it (pilot.py). It reads them again every hour, and puts
only what changed in the owner's browser since, so a sign-in Swim's browser renewed on its own is not undone.

The server keeps only the list and the ticks, never a cookie:

    config.json      `browsers`: one entry per profile synced (browser, profile, its name, the last sync's outcome)
    workspace.json   `browsers`: the ids of the profiles ticked there (access.py, like an account)

A new one is ticked in the workspace it was added from. Unticked, the desktop app takes back out of that
workspace's browser the cookies it put there and nobody changed since.

Standard library only.
"""
from __future__ import annotations

import re

from . import store

# What the server keeps of each sync; the cookies themselves stay on the computer that read them.
OUTCOME = ("synced", "count", "error")


def _ident(browser: str, profile: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{browser} {profile}".lower()).strip("-")


def profiles() -> list[dict]:
    """The profiles synced, as kept: id, browser, profile (its folder or name in the browser), name, account,
    added, and the last sync's outcome (`synced`, `count`, `error`)."""
    return list(store._load_config().get("browsers") or [])


def get(pid: str) -> dict | None:
    return next((p for p in profiles() if p["id"] == pid), None)


def _write(items: list[dict]) -> None:
    cfg = store._load_config()
    cfg["browsers"] = items
    store.write_json(store._config_path(), cfg)


def add(browser: str, profile: str, name: str = "", account: str = "", wid: str = "zero") -> dict:
    """Sync a browser's profile, ticked in `wid`. Added again, it keeps its id and its ticks."""
    browser, profile = str(browser or "").strip(), str(profile or "").strip()
    if not browser or not profile:
        raise ValueError("pick a browser and one of its profiles")
    pid = _ident(browser, profile)
    with store.lock:
        items = profiles()
        was = next((p for p in items if p["id"] == pid), None)
        entry = {**(was or {"synced": "", "count": 0, "error": "", "added": store.now()}),
                 "id": pid, "browser": browser, "profile": profile, "name": str(name or profile).strip()[:80],
                 "account": str(account or "").strip()[:120]}
        _write([entry if p["id"] == pid else p for p in items] if was else [*items, entry])
    if not was:
        from . import access
        access.grant(wid, "browser", [pid], True)
    return entry


def remove(pid: str) -> bool:
    """Stop syncing a profile: unticked everywhere (the desktop app takes its cookies back out), and forgotten."""
    with store.lock:
        items = profiles()
        if not any(p["id"] == pid for p in items):
            return False
        _write([p for p in items if p["id"] != pid])
        for ws in store.workspaces():
            if pid in (ws.get("browsers") or []):
                store.update_workspace(ws["id"], {"browsers": [i for i in ws["browsers"] if i != pid]})
    return True


def synced(pid: str, count: int = 0, error: str = "") -> dict:
    """The desktop app's word after a sync: how many cookies it read, or why it could not."""
    with store.lock:
        items, out = profiles(), None
        for p in items:
            if p["id"] == pid:
                p.update(count=max(0, int(count or 0)), error=str(error or "")[:300])
                if not error:
                    p["synced"] = store.now()
                out = p
        if out is None:
            raise ValueError("not synced")
        _write(items)
    return out


def plan() -> list[dict]:
    """For the desktop app: each profile synced, its name and account (the browser's bar names it, desktop/profiles.js),
    with the workspaces it goes to (`to`). A profile ticked
    nowhere is still listed, with none: what it put before is taken back out. A project gets what the workspace it is
    in ticks (store.inherited), in its own browser; graduated, they are taken back out as for an untick."""
    spaces = store.workspaces()
    return [{"id": p["id"], "browser": p["browser"], "profile": p["profile"], "name": p.get("name") or p["profile"],
             "account": p.get("account") or "", "to": [w["id"] for w in spaces if p["id"] in (store.inherited(w).get("browsers") or [])]} for p in profiles()]
