"""Keys kept out of an agent's shell.

A key that can spend the owner's money (an ad platform's token that creates and changes campaigns) is its MCP
server's alone: there every call has a name the gate reads and asks about (gate.paying). In the shell the same token
would let a script saved to a file, then run, change the account with nothing asked. So a route of the catalog may say
`"shell": "<another key>"`: its own key never reaches a run's environment (`effective` takes it out, whatever the
workspace ticks), and the key named there, a read-only one the owner adds for reports, does, once Swim has checked
with the service that it cannot write (`CHECKS`, one entry per key; kept by the token's hash in Zero's
`runs/shellkeys.json`). Not checked, or able to write: not given, and the agent is told why (`prompt`).

It closes the easy way, not every way: an agent's run is the owner's user on this computer, and could still read the
files Swim keeps its keys in. That takes meaning to; a script that just reads its environment no longer can.
Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request

from . import store

RETRY = 600  # seconds before a check that could not be made is tried again
_failed: dict[str, tuple[float, str]] = {}


def held() -> dict[str, dict]:
    """Each key kept out of the shell: the read-only key given in its place, and the service it is of."""
    from . import catalog
    return {r["key"]: {"shell": r["shell"], "service": s["name"]}
            for s in catalog.services() for r in s["routes"] if r.get("shell") and r.get("key")}


def _meta(token: str) -> str:
    """Why this Meta token is not read-only, or "": asked of Meta itself, what the token was granted."""
    req = urllib.request.Request("https://graph.facebook.com/me/permissions", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=10) as r:
        got = json.loads(r.read()).get("data")
    if not isinstance(got, list) or not got:
        raise ValueError("Meta did not say what it may do")
    can = {str(p.get("permission")) for p in got if p.get("status") == "granted"}
    if writes := sorted(can & {"ads_management", "business_management", "pages_manage_ads", "catalog_management"}):
        return f"it may change the account ({', '.join(writes)}): make one with ads_read only"
    return ""


CHECKS = {"META_ADS_READ_TOKEN": _meta}


def _path():
    return store.state_dir("zero") / "runs" / "shellkeys.json"


def refused(name: str, value: str) -> str:
    """Why this read-only key is not given to the shell, or "" when it was checked and cannot write."""
    check = CHECKS.get(name)
    if not check:
        return "Swim has no way to check that it only reads"
    h = hashlib.sha256(f"{name}:{value}".encode()).hexdigest()[:24]
    kept = store.read_json(_path(), {})
    if h in kept:
        return kept[h]["why"]
    if h in _failed and time.time() - _failed[h][0] < RETRY:
        return _failed[h][1]
    try:
        why = check(value)
    except (OSError, ValueError, urllib.error.URLError) as e:
        _failed[h] = (time.time(), f"it could not be checked yet ({type(e).__name__})")
        return _failed[h][1]
    with store.lock:
        store.write_json(_path(), {**store.read_json(_path(), {}), h: {"why": why, "at": store.now()}})
    return why


def sift(env: dict) -> tuple[dict, list[str], dict[str, str]]:
    """A run's keys less what the shell must not hold: (the keys, the names taken out, why each read-only key was)."""
    out, gone, why = dict(env), [], {}
    for name, h in held().items():
        if name in out or name in os.environ:  # one Swim's own process holds is not handed down either
            gone.append(name)
        out.pop(name, None)
        if h["shell"] in out and (no := refused(h["shell"], out[h["shell"]])):
            out.pop(h["shell"])
            gone.append(h["shell"])
            why[h["shell"]] = no
    return out, gone, why


def reads(ws: dict, name: str) -> str:
    """The token Swim itself reads a service with: the read-only one when the workspace has it, else the held one."""
    from . import settings
    ws = store.inherited(ws)
    shell = held().get(name, {}).get("shell", "")
    return (shell and settings.key(ws, shell)) or settings.key(ws, name) or (
        settings.global_values().get(name, "") if any(c.get("key") == name and c["id"] in (ws.get("connections") or [])
                                                      for c in settings.connections()) else "")


def prompt(ws: dict) -> str:
    """What an agent is told: which keys its shell does not get, and the read-only one its scripts use."""
    from . import settings
    ws = store.inherited(ws)
    on = {c.get("key") for c in settings.connections() if c["id"] in (ws.get("connections") or [])}
    eff = settings.effective(ws)
    lines = []
    for name, h in held().items():
        if name not in on:
            continue
        shell = h["shell"]
        have = (f"Your scripts that read (reports, exports) use `${shell}`, a token that only reads." if shell in eff["env"]
                else f"`${shell}` is there but not given to you: {eff['held'][shell]}. Tell the owner." if shell in eff.get("held", {})
                else f"For scripts that read (reports, exports), ask the owner to add a key named `{shell}`, a token that only reads, "
                     f"in Settings, and tick it here; until then read through the server's tools.")
        lines.append(f"- {h['service']}: its key (`{name}`) is its server's alone and is not in your shell: every change goes "
                     f"through its tools, where Swim reads it. {have} Never look for the key elsewhere.")
    return "\n## Keys your shell does not get\n" + "\n".join(lines) + "\n" if lines else ""
