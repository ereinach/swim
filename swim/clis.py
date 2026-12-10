"""Command-line tools: the programs an agent runs from its shell to act on an outside service (railway, gh,
vercel, fly, supabase, wrangler).

The tools are data, in `clis.json` beside this file: one entry each, with the names its program goes by, the
tokens it reads from its environment and, for each, the read-only command that says whose it is. Another tool
is another entry.

A tool is a workspace's once that workspace holds one of its tokens, as a key of its own (settings.py) or a
shared key ticked for it: its agents then get the token as an environment variable, and the program uses it.
Per workspace only: the owner's own login on this computer (`railway login`, `gh auth login`) is never an
agent's. `guard` sees to it: for a tool the workspace does not have, the agent's run gets a token that is
none (`NONE`), which the program takes before any login it kept, and refuses.

Swim runs one thing itself, the entry's `check` (`railway whoami`), with the workspace's token: read-only,
on the owner's click or right after a token is saved. What it said is kept in the workspace's
`runs/clis.json`. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import settings, store

NONE = "not-connected-in-swim"  # a token that is none: the program refuses it instead of using the owner's login
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def tools() -> list[dict]:
    return json.loads(Path(__file__).with_name("clis.json").read_text(encoding="utf-8"))["tools"]


def get(cid: str) -> dict:
    for c in tools():
        if c["id"] == cid:
            return c
    raise KeyError(cid)


def found(c: dict) -> str:
    """Where the tool's program is on this computer, "" when it is not installed."""
    for name in c["commands"]:
        path = shutil.which(name)
        if path:
            return path
    return ""


def _names(c: dict) -> list[str]:
    return [k["name"] for k in c["keys"]]


def held(c: dict, env: dict) -> str:
    """The token of this tool a workspace's agents run with (`env`, settings.effective's), by its name. "" when none."""
    return next((n for n in _names(c) if env.get(n)), "")


def guard(env: dict) -> dict:
    """What to add to an agent's environment so that a tool its workspace does not have cannot use the owner's own
    login: each of its tokens set to one that is none."""
    return {n: NONE for c in tools() if not held(c, env) for n in _names(c)}


def _checks(wid: str) -> Path:
    return store.state_dir(wid) / "runs" / "clis.json"


def status(ws: dict, c: dict, env: dict | None = None) -> dict:
    """One tool as a workspace has it, for the page: installed or not, connected or not, and what its last check said."""
    env = settings.effective(ws)["env"] if env is None else env
    name = held(c, env)
    own = {k["name"] for k in settings.workspace_keys(ws["id"])}
    checked = (store.read_json(_checks(ws["id"])) or {}).get(c["id"])
    return {"kind": "cli", "id": c["id"], "name": c["name"], "icon": c.get("icon") or c["id"], "about": c["about"],
            "command": c["commands"][0], "installed": bool(found(c)), "install": c.get("install", ""),
            "docs": c.get("docs", ""), "connected": bool(name), "key": name,
            "shared": bool(name) and name not in own,  # a shared key ticked here: taken off under Keys, not here
            "keys": [{k: v for k, v in key.items() if k != "check"} | {"checks": bool(key.get("check"))} for key in c["keys"]],
            "checked": checked if checked and checked.get("key") == name else None}


def listing(ws: dict) -> list[dict]:
    env = settings.effective(ws)["env"]
    return [status(ws, c, env) for c in tools()]


def check(ws: dict, c: dict) -> dict:
    """Run the tool's read-only check with the workspace's token, and keep what it said: {"ok", "line", "key", "at"}.
    `ok` is None when nothing could be checked (not installed, or a token no command can tell about)."""
    env = settings.effective(ws)["env"]
    name, path = held(c, env), found(c)
    words = next((k.get("check") for k in c["keys"] if k["name"] == name), None)
    out = {"ok": None, "line": "", "key": name, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if not name:
        out.update(ok=False, line="No token yet.")
    elif not path:
        out["line"] = f"{c['commands'][0]} is not installed on this computer."
    elif not words:
        out["line"] = "Saved. No command can check this kind of token: it shows at its first use."
    else:
        run_env = {**os.environ, **guard({}), name: env[name], "NO_COLOR": "1", "CI": "1"}  # never the owner's own login
        try:
            done = subprocess.run([path, *words], env=run_env, cwd=str(store.home()), stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=30)
            said = _ANSI.sub("", done.stdout.strip() or done.stderr.strip()).strip().splitlines()
            bad = done.returncode != 0 or (said and re.search(r"\bunauthori[sz]ed\b|\bnot logged in\b|\binvalid\b", said[0], re.I))
            out.update(ok=not bad, line=(said[0][:200] if said else ("It answered nothing." if bad else "It works.")))
        except subprocess.TimeoutExpired:
            out.update(ok=False, line="It did not answer in 30 seconds.")
        except OSError as exc:
            out.update(ok=False, line=str(exc)[:200])
    with store.lock:
        kept = store.read_json(_checks(ws["id"])) or {}
        _checks(ws["id"]).parent.mkdir(exist_ok=True)
        store.write_json(_checks(ws["id"]), {**kept, c["id"]: out})
    return out


def connect(wid: str, cid: str, key: str, value: str) -> dict:
    """Give a workspace a tool: save its token as a key of the workspace's own, then check it. Its other tokens
    are taken off, so the program has one to go by. Returns the tool's status."""
    c = get(cid)
    if key not in _names(c):
        raise ValueError(f"{c['name']} takes {' or '.join(_names(c))}")
    if not str(value).strip() or str(value).strip() == NONE:
        raise ValueError("paste the token")
    settings.set_workspace_key(wid, key, str(value))
    own = {k["name"] for k in settings.workspace_keys(wid)}
    for other in _names(c):
        if other != key and other in own:
            settings.set_workspace_key(wid, other, None)
    ws = store.workspace(wid)
    check(ws, c)
    return status(ws, c)


def disconnect(wid: str, cid: str) -> dict:
    """Take a tool off a workspace: its tokens among the workspace's own keys are removed."""
    c = get(cid)
    own = {k["name"] for k in settings.workspace_keys(wid)}
    for name in _names(c):
        if name in own:
            settings.set_workspace_key(wid, name, None)
    return status(store.workspace(wid), c)


def prompt(env: dict) -> str:
    """What an agent is told about command-line tools: the ones its workspace has, and how to ask for another."""
    have, lack = [], []
    for c in tools():
        name = held(c, env)
        if name and found(c):
            have.append(f"- `{c['commands'][0]}` ({c['name']}): {c['about']} Its token is in `${name}`.")
        else:
            lack.append(f"`{c['id']}` ({c['name']}" + (", not installed on this computer" if not found(c) else "") + ")")
    if not have and not lack:
        return ""
    text = "\n## Command-line tools\n"
    if have:
        text += ("This workspace has these, with a token of its own. Run them from your shell, and never print or copy a token:\n"
                 + "\n".join(have) + "\n")
    if lack:
        text += ("Not connected here: " + ", ".join(lack) + ". The owner's own login on this computer is not yours: these "
                 f"refuse to run for you (their token reads `{NONE}`), so never try to log in or work around it. When the work "
                 "needs one, ask for it with a connect block (below).\n")
    return text
