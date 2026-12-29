"""Shared sign-ins: the sites whose sign-in a workspace lets the server's browser use (headless.py).

The owner signs in to a site in a workspace's browser, in the desktop window, and shares that site with the lock
in the browser's bar (`web/lock.js`). The desktop app then sends the site's sign-in here (`desktop/signins.js`):
its cookies and what its pages keep in their storage. When the window is closed, the pilot acts in the server's
own browser, signed in with them. What that browser changed (a cookie a site replaces at each use) goes back to
the Mac's profile when the window opens, so neither signs the other out.

    <workspace>/.swim/runs/browser/<site>.json    one file per shared site: the file is the share

Each file holds `rev`, a number that grows with each change, and `by`, who made the last one ("mac" or "server"):
the desktop app takes what the server changed, and sends what changed on the Mac.

Rules, kept here whatever asks:
- Only the sites the owner shares, one workspace at a time. Nothing else leaves the Mac.
- A site in `REFUSED` is never shared (LinkedIn looks for a browser with no screen: it stays on the Mac's reader).
- A sign-in is never given to an agent: only the desktop app and the server's browser read `state`.
- The files are readable by Swim's user only, under `runs/`, never committed.

Standard library only.
"""
from __future__ import annotations

import ipaddress
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import store

REFUSED = {"linkedin.com": "LinkedIn looks for browsers with no screen and may restrict the account: it stays on this computer, read by Swim's own reader."}
# Labels that are part of a public ending under a two-letter country (co.uk, gc.ca, gouv.qc.ca): the site is one label more.
ENDINGS = {"co", "com", "org", "net", "gov", "gouv", "gob", "govt", "gc", "qc", "on", "bc", "ab", "ac", "edu", "or", "ne", "nhs"}
def sharers(wid: str) -> list[str]:
    """The workspaces whose browsers use these sign-ins: the one that keeps them and its projects."""
    home = store.perimeter(wid)
    return [home] + [w["id"] for w in store.workspaces() if w.get("under") == home]


WANTS = "The server's browser was asked to sign in: sign in again in this workspace's browser, on this computer."


def site(url: str) -> str:
    """The site an address belongs to, as its sign-in is shared: `app.venn.ca` and `venn.ca` are `venn.ca`,
    `apps.cra-arc.gc.ca` is `cra-arc.gc.ca`. "" when the address names none."""
    url = str(url or "").strip()
    try:
        host = (urlsplit(url if "://" in url else "//" + url).hostname or "").lower().strip(".")
    except ValueError:
        return ""
    if not host or not re.fullmatch(r"[a-z0-9.-]+", host):
        return ""
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    labels = host.split(".")
    if len(labels) < 2:
        return host if host == "localhost" else ""
    n = 2
    while n < len(labels) and len(labels[-1]) == 2 and labels[-n] in ENDINGS:
        n += 1
    return ".".join(labels[-n:])


def within(host: str, of: str) -> bool:
    """Whether a host (or a cookie's domain) is of that site."""
    host = str(host or "").lower().lstrip(".")
    return host == of or host.endswith("." + of)


def refused(of: str) -> str:
    """Why a site's sign-in is never shared, or ""."""
    return next((why for no, why in REFUSED.items() if within(of, no)), "")


def _dir(wid: str):
    """Where a workspace's shared sign-ins are kept. A project has none of its own: it uses, and shares into, those of
    the workspace it is in (store.perimeter), each browser kept in step with the one file as two computers would be."""
    return store.state_dir(store.perimeter(wid)) / "runs" / "browser"


def _path(wid: str, of: str):
    if not of or site(of) != of:
        raise ValueError("not a site")
    return _dir(wid) / f"{of}.json"


def load(wid: str, of: str) -> dict | None:
    """A shared site as kept, its sign-in included; None when it is not shared."""
    try:
        return store.read_json(_path(wid, of)) or None
    except ValueError:
        return None


def _save(wid: str, data: dict) -> None:
    path = _path(wid, data["site"])
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)  # the folder first: the file is never readable by another user, even as it is written
    store.write_json(path, data)
    os.chmod(path, 0o600)


def _public(d: dict) -> dict:
    return {"site": d["site"], "since": d.get("since", ""), "synced": d.get("synced", ""), "by": d.get("by", ""),
            "rev": d.get("rev", 0), "wants": d.get("wants", ""), "held": bool(d.get("cookies") or d.get("origins"))}


def listing(wid: str, folder=None) -> list[dict]:
    """The sites a workspace shares, without their sign-ins: since when, last in step when and from where (`by`),
    whether the server holds a sign-in yet (`held`) and whether it was asked to sign in again (`wants`). `folder`,
    its _dir() when the caller has it (plan)."""
    folder = folder or _dir(wid)
    if not folder.is_dir():
        return []

    def make() -> list[dict]:
        out = [store.read_json(p) for p in sorted(folder.glob("*.json"))]
        return [_public(d) for d in out if d and d.get("site")]
    return store.kept_folder(folder, make)  # the desktop app asks every minute: the sign-ins are read once they change


def share(wid: str, url: str) -> dict:
    """Share the site of an address with the server's browser. Its sign-in comes next, from the desktop app."""
    of = site(url)
    if not of:
        raise ValueError("This page has no site to share: open the site first.")
    why = refused(of)
    if why:
        raise ValueError(why)
    with store.lock:
        d = load(wid, of)
        if not d:
            d = {"site": of, "since": store.now(), "rev": 0, "by": "", "synced": "", "wants": "", "agent": "",
                 "cookies": [], "origins": []}
            _save(wid, d)
    return _public(d)


def stop(wid: str, of: str) -> bool:
    """Stop sharing a site: its sign-in is removed from the server. The Mac keeps its own."""
    with store.lock:
        try:
            path = _path(wid, of)
        except ValueError:
            return False
        if not path.exists():
            return False
        path.unlink()
        store.read_json(path)  # what was read before is let go
    from . import pulse
    pulse.changed(wid, "")
    return True


def plan() -> dict:
    """What the desktop app keeps in step: per workspace, each shared site with its `rev` and who changed it last."""
    out = {}
    every = store.workspaces()
    paths = {w["id"]: w["path"] for w in every}
    for ws in every:  # _dir() of each, from the list: asking the store for each is most of the time (every minute)
        home = ws.get("under") if ws.get("under") in paths else ws["id"]
        sites = {d["site"]: {"rev": d["rev"], "by": d["by"]} for d in listing(ws["id"], Path(paths[home]) / ".swim" / "runs" / "browser")}
        if sites:
            out[ws["id"]] = sites
    return out


def _cookies(cookies, of: str) -> list[dict]:
    return [c for c in cookies or [] if isinstance(c, dict) and c.get("name") is not None and within(c.get("domain", ""), of)]


def _origins(origins, of: str) -> list[dict]:
    out = []
    for o in origins or []:
        if isinstance(o, dict) and within(urlsplit(str(o.get("origin", ""))).hostname or "", of) and o.get("localStorage"):
            out.append({"origin": o["origin"], "localStorage": [{"name": str(i.get("name", "")), "value": str(i.get("value", ""))}
                                                                  for i in o["localStorage"] if isinstance(i, dict)]})
    return out


def _same(d: dict, cookies: list[dict], origins: list[dict]) -> bool:
    """Whether a sign-in is the one kept. A cookie whose end date alone moved is the same one."""
    def key(cs, os_):
        return (sorted((c.get("domain", ""), c.get("path", "/"), c["name"], c.get("value", "")) for c in cs),
                sorted((o["origin"], tuple(sorted((i["name"], i["value"]) for i in o["localStorage"]))) for o in os_))
    return key(d.get("cookies") or [], d.get("origins") or []) == key(cookies, origins)


def put(wid: str, of: str, cookies, origins, by: str, agent: str = "") -> dict:
    """Keep a shared site's sign-in as one side has it now (`by`: "mac" or "server"). Only what is of that site is
    kept. The storage of an origin not named stays as it was: each browser sends the origins it has seen.
    A sign-in from the Mac clears `wants`. Answers the site without its sign-in, its `rev` grown when it changed."""
    with store.lock:
        d = load(wid, of)
        if not d:
            raise ValueError(f"{of} is not shared")
        cookies, origins = _cookies(cookies, of), _origins(origins, of)
        named = {o["origin"] for o in origins}
        origins += [o for o in d.get("origins") or [] if o["origin"] not in named]
        fresh = not _same(d, cookies, origins)
        cleared = by == "mac" and bool(d.get("wants")) and bool(cookies)
        if fresh or cleared or (by == "mac" and agent and agent != d.get("agent")):
            d = {**d, "cookies": cookies, "origins": origins, "agent": agent or d.get("agent", ""),
                 "wants": "" if by == "mac" else d.get("wants", "")}
            if fresh:
                d.update(rev=d.get("rev", 0) + 1, by=by, synced=store.now())
            _save(wid, d)
        elif by == "mac" and not d.get("synced"):
            d = {**d, "synced": store.now()}
            _save(wid, d)
    return _public(d)


def wanted(wid: str, of: str) -> None:
    """The server's browser met a sign-in page on a shared site: said on the lock and above the workspace's pages."""
    with store.lock:
        d = load(wid, of)
        if d and not d.get("wants"):
            _save(wid, {**d, "wants": WANTS})


def for_browser(wid: str) -> tuple[dict, str]:
    """What the server's browser starts a workspace with: every shared sign-in, as Playwright's storage state, and
    the name the Mac's browser gives itself (so a site sees the same browser)."""
    cookies, origins, agent = [], [], ""
    for d in listing(wid):
        full = load(wid, d["site"]) or {}
        cookies += full.get("cookies") or []
        origins += full.get("origins") or []
        agent = agent or full.get("agent", "")
    return {"cookies": cookies, "origins": origins}, agent


def took(wid: str, state: dict) -> None:
    """The server's browser, after it acted: what it holds now for each shared site is kept, when it changed."""
    for d in listing(wid):
        of = d["site"]
        cookies = _cookies(state.get("cookies"), of)
        if not cookies and not _origins(state.get("origins"), of):
            continue  # it holds nothing of this site: never a reason to forget the Mac's sign-in
        put(wid, of, cookies, state.get("origins"), "server")


def problems(wid: str) -> list[dict]:
    """For the health line: the shared sites the server's browser could not get into."""
    return [{"account": f"site:{d['site']}", "app": "browser", "name": d["site"], "error": d["wants"], "fix": "browser"}
            for d in listing(wid) if d["wants"]]
