"""Health: the connections a service refuses, said on a line above a workspace's pages.

A connection that fails on the service's side (an account expired, a key refused, a sign-in lost) is kept here by
the routine that met it, per account, and cleared by its next call that goes well. Failing to reach the service at
all (this computer offline, `composio.Offline`) is not kept: it is the network, not the connection.

    Zero's .swim/runs/health.json     per account: its app, the error, since when

`problems(wid)` is what a workspace's pages show: the accounts it uses that fail, each with where it is fixed:
Settings for what is connected once for every workspace (the apps, Zero's sign-ins), the workspace's Preferences for
a sign-in of its own, its browser for a shared site the server's browser was asked to sign in to (signins.py). Under `runs/`, never committed.
"""
from __future__ import annotations

from . import composio, sessions, signins, store

HOME = "zero"
STATES = {"EXPIRED": "expired: connect it again", "FAILED": "its connection failed: connect it again",
          "DISABLED": "turned off in Composio", "INACTIVE": "inactive: connect it again"}


def _path():
    return store.state_dir(HOME) / "runs" / "health.json"


def load() -> dict:
    return store.read_json(_path()) or {}


def refused(exc: BaseException) -> bool:
    """Whether a failure is the service's answer (kept) rather than the network's (not kept)."""
    return isinstance(exc, ValueError) and not isinstance(exc, composio.Offline)


def failed(acc: str, app: str, error) -> None:
    error = " ".join(str(error).split())[:300] or "no reason given"
    with store.lock:
        kept = load()
        was = kept.get(acc) or {}
        kept[acc] = {"app": app, "error": error, "since": was.get("since") or store.now()}
        _path().parent.mkdir(parents=True, exist_ok=True)
        store.write_json(_path(), kept)


def fine(acc: str) -> None:
    with store.lock:
        kept = load()
        if kept.pop(acc, None) is not None:
            store.write_json(_path(), kept)


def watch(acc: str, app: str, fn):
    """Run one call on an account: a refusal is kept, a success clears it. The failure is raised as it was."""
    try:
        got = fn()
    except Exception as exc:
        if refused(exc):
            failed(acc, app, exc)
        raise
    fine(acc)
    return got


def _session(s: dict) -> str:
    if s["on"] and not s["signed"]:
        return "signed out: sign in again"
    if s["on"] and s["error"] and not s["pushback"]:
        return s["error"]
    return ""


def problems(wid: str) -> list[dict]:
    """The connections this workspace uses that fail: app, name, error, and where to fix it (`settings` or `workspace`)."""
    from . import calls
    ws = store.workspace(wid)
    ticked = list(ws.get("accounts") or [])
    listing = {a["id"]: a for a in composio.public()["accounts"]}
    if wid == HOME:  # the recorders: no workspace ticks one, Zero reads them all
        ticked += [a for a, x in listing.items() if x["app"] in calls.PROVIDERS and a not in ticked]
    kept, out = load(), []
    for acc in ticked:
        a = listing.get(acc)
        if not a:
            continue
        error = STATES.get(a["status"], "") or (kept.get(acc) or {}).get("error", "")
        if error:
            out.append({"account": acc, "app": a["app"], "name": a["alias"] or a["name"], "error": error, "fix": "settings", "reconnect": True})
    for service, info in sessions.SERVICES.items():
        own = sessions.load(wid, service)
        if own["on"]:  # its own sign-in: fixed where it was made
            error = _session(own)
            fix = "settings" if wid == HOME else "workspace"
        elif wid != HOME and sessions.account(HOME, service) in ticked:
            error, fix = _session(sessions.load(HOME, service)), "settings"
        else:
            continue
        if error:
            out.append({"account": sessions.account(wid if own["on"] else HOME, service), "app": service,
                        "name": info["name"], "error": error, "fix": fix})
    return out + signins.problems(wid)  # a shared site the server's browser could not get into: fixed in the browser
