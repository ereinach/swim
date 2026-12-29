"""Workspaces, the state the page loads, preferences, connections, keys and apps."""
from __future__ import annotations

import sys
import threading
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from .. import pulse, runners
from .. import access, cookiesync, day, agent, agents, apps, auth, catalog, composio, directory, focus, guardian, h2h, lessons, mail, mcpcheck, people, permissions, pilot, settings, setup, store, terminal, usage
from .common import PORT, DEV, fast, web_version, Text

router = APIRouter()

class NewWorkspace(BaseModel):
    path: str
    name: str | None = None
    agent_name: str | None = None  # what its main agent is called; left out, its name ending in -y (store.default_agent_name)
    setup: bool = True  # a folder that already holds a project is set up by Main in a first thread


class WorkspacePatch(BaseModel):
    name: str | None = None
    agent_name: str | None = None  # "" goes back to the default
    colour: str | None = None
    permission_mode: str | None = None
    runner: str | None = None  # what its agents run on: "claude", "codex", or "" for Zero's (runners.py)
    model: str | None = None
    model_source: str | None = None
    resources: list[dict] | None = None
    panels: list[str] | None = None  # the panels switched on in it (store.PANELS)
    off: list[str] | None = None  # the parts switched off in it (store.PARTS)
    general: list[str] | None = None  # the general specialists and skills ticked here (store.general)
    under: str | None = None  # "zero": a project of Zero's, off the rail; "": a workspace again (store.is_project)
    people: bool | None = None  # whether its agents reach the address book (store.people_on)
    mail_about: str | None = None  # what mail belongs in it: the router sorts by it (mail.about)
    guardian: dict | None = None  # when it steps in, and why the owner turned it on (guardian.py)
    h2h: str | None = None  # what its agent does toward people by itself: "off" or "drafts" (h2h.py)
    accountability: dict | None = None  # the day's goals, the hourly take-over and the guardian's voice: Zero's only (day.py)


class NewAccount(BaseModel):
    app: str
    name: str = ""
    home: str = ""  # the workspace it is connected from, when not Settings: the account is then its own (access.py)


class Preferences(BaseModel):
    permission_mode: str | None = None
    model: str | None = None
    model_source: str | None = None
    runner: str | None = None
    quick_keys: str | None = None  # the quick bar's keys (quick.py)
    agent_reserve: int | None = None  # % of each window kept for the owner (budget.py)
    auto_at_once: int | None = None  # automated turns at a time, 0 for no limit (waitline.py)
    agent_load: int | None = None  # % of the cores: the load above which another turn waits (ram.py)
    agent_room: int | None = None  # MB of memory kept available before another turn starts (ram.py)
    onward_turns: int | None = None  # turns in a row an agent takes by itself, 0 for none (onward.py)


class Connection(BaseModel):
    name: str
    url: str = ""  # a remote MCP server
    key: str = ""
    command: str = ""  # or a local one: the command line that starts it, given `keys` as environment variables
    keys: list[str] = []


class FromCatalog(BaseModel):
    route: int = 0
    keys: dict[str, str] = {}


def _quiet(read, wid: str) -> int:
    """A count the rail shows, 0 when it cannot be read: the state still loads."""
    try:
        return read(wid)
    except Exception:
        return 0


STATE_FRESH = 1.0  # seconds an answer of /api/state is given again while nothing was announced (pulse.changed)
_state_lock = threading.Lock()
_state_kept: dict[bool, tuple[int, float, bytes]] = {}  # local or not -> (pulse.seq, when it was made, the answer)


@router.get("/api/state")
def state(request: Request):
    """The rail and the settings every page holds. Every open window (the main one, the projector's, the phone) asks
    for it at each change the pulse announces, at once: one answer is made and given to all of them, again until
    something changes or STATE_FRESH passes (for what is not announced: a terminal ending, the usage)."""
    local = getattr(request.state, "local", True)
    with _state_lock:  # the windows asking together wait for the one answer instead of each making it
        seq, kept = pulse.seq, _state_kept.get(local)
        if kept and kept[0] == seq and time.monotonic() - kept[1] < STATE_FRESH:
            body = kept[2]
        else:
            made = time.monotonic()
            body = _state(local).body
            _state_kept[local] = (seq, made, body)  # seq as read before: a change made meanwhile makes it again
    return Response(body, media_type="application/json")


KEPT = 60.0  # seconds a part of the state is given again while nothing was announced for it: a safety net only.
# What changes without an announcement (a terminal ending, git touched from outside, the browser's holder) is _quick, made
# at every answer. Kept 5 seconds before, every window's refresh every 10 seconds made the whole state again.
_ws_kept: dict[str, tuple[tuple, float, dict]] = {}  # workspace -> (pulse.mark, when it was made, its entry)
_all_kept: dict[bool, tuple[tuple, float, dict]] = {}  # local or not -> (pulse.zero and the workspaces, when made, what no workspace holds)


def _state(local: bool):
    """Made from parts, each kept until something is announced for it: an agent at work in one project writes its
    thread many times a second, and every window then asks again; only that project's entry is made again."""
    now, out = time.monotonic(), []
    for ws in store.workspaces():
        mark, kept = pulse.mark(ws["id"]), _ws_kept.get(ws["id"])
        if not (kept and kept[0] == mark and now - kept[1] < KEPT):
            kept = _ws_kept[ws["id"]] = (mark, now, _entry(ws))
        out.append({**ws, **kept[2], **_quick(ws)})
    # settings, access and agents are Zero's files, Swim's own, or a workspace.json (store.workspaces' list, kept by stat)
    rest, kept = (pulse.zero(), store.workspaces_stamp()), _all_kept.get(local)
    if not (kept and kept[0] == rest and now - kept[1] < KEPT):
        kept = _all_kept[local] = (rest, now, _all(local))
    return fast({"workspaces": out, **kept[2], "usage": usage.usage()})


def _entry(ws: dict) -> dict:
    """What the rail shows of one workspace, beside what workspace.json says."""
    every = store.thread_heads(ws["id"], shared=True)  # no messages, no copy: the rail only counts
    threads = [t for t in every if not t["archived"] and not t.get("quick") and not t.get("hidden") and not store.quiet(t)]  # a background thread counts once it needs the owner
    return {"unread": sum(1 for t in threads if t["unread"]),
            "open": len(threads), "latest": max((t.get("updated") or "" for t in threads), default=""),  # Zero's Projects list
            "unread_mail": _quiet(lambda w: mail.unread_count(w, wait=False), ws["id"]),
            "focus": focus.count(ws["id"], every, wait=False),
            "working": sum(1 for t in threads if agent.running(t)),
            "busy": [t["id"] for t in threads if agent.running(t)],  # chime.js: one that stops rings
            "runs": [t["id"] for t in threads if agent.running(t)],  # chime.js: one that stops rings
            "asking": sum(1 for t in threads if permissions.pending(t)),
            "asked": [a["id"] for t in threads for a in permissions.pending(t)],  # chime.js: a new one rings
            "lessons": lessons.unseen(ws["id"]),  # what its specialists learned that the owner has not looked at (lessons.py)
            "own_keys": settings.workspace_keys(ws["id"]), "models": settings.model_sources(ws)}


def _quick(ws: dict) -> dict:
    """What a workspace's entry holds that may change with no announcement, cheap enough to make at every answer."""
    return {"browsing": pilot.browsing(ws["id"]),  # the threads whose agent is at work in its own pane
            "browser": pilot.held(ws["id"]),  # the thread driving its browser: the projector leaves it be
            "shortcuts": terminal.shortcuts(ws), "terminals": terminal.listing(ws["id"]),
            "git": store.git_info(ws["path"])}


def _all(local: bool) -> dict:
    """What no workspace holds: the settings, who may use what, the agents. No thread's turn changes it."""
    listed = access.accounts()  # once: the table reads it too
    return {"permission_modes": store.PERMISSION_MODES, "colours": store.BANK, "auth": auth.state(),
            "tools": {"known": permissions.known(), "global": permissions.global_prefs(), "levels": permissions.LEVELS},
            "settings": {**settings.public(), "accounts": listed, "catalog": catalog.public(), "browsers": cookiesync.profiles()},
            "access": access.table(listed),
            "models": settings.model_sources(), "runners": runners.listing(),
            "general": {"agents": agents.listing("zero"), "skills": agents.library("zero")},
            "apps": apps.installed() if local else [],  # "Open in" opens on the server: only for the page on it
            "host": {"local": local, "platform": sys.platform}, "dev": DEV, "web": web_version() if DEV else 0}


# The global admin defines them; a workspace is given them tick by tick (routes/access.py).

@router.put("/api/preferences")
def save_preferences(body: Preferences):
    return settings.set_preferences(body.permission_mode, body.model, body.model_source, body.quick_keys, body.runner,
                                  body.agent_reserve, body.auto_at_once, body.agent_room, body.onward_turns,
                                  body.agent_load)


@router.post("/api/connections")
def add_connection(body: Connection):
    return settings.add_connection(body.name, body.url, body.key, body.command, body.keys)


@router.post("/api/catalog/{sid}")
def add_from_catalog(sid: str, body: FromCatalog):
    """Add a service of the catalog: a connection."""
    return catalog.add(sid, body.route, body.keys)


@router.post("/api/connections/{cid}/check")
def check_connection(cid: str):
    """Start the connection's server and ask it for its tools, or say why it cannot answer."""
    return mcpcheck.check(cid)


@router.delete("/api/connections/{cid}")
def remove_connection(cid: str):
    settings.remove_connection(cid)
    return {"ok": True}


@router.put("/api/keys/{name}")
def save_key(name: str, body: Text):
    return settings.set_key(name, body.text)


@router.delete("/api/keys/{name}")
def remove_key(name: str):
    return settings.set_key(name, None)


@router.put("/api/ws/{wid}/keys/{name}")
def save_workspace_key(wid: str, name: str, body: Text):
    return settings.set_workspace_key(wid, name, body.text)


@router.delete("/api/ws/{wid}/keys/{name}")
def remove_workspace_key(wid: str, name: str):
    return settings.set_workspace_key(wid, name, None)


# The owner's accounts on outside services, through Composio (composio.py). Connected once, here;
# a workspace's agents act only on the ones ticked for it (routes/access.py).

@router.post("/api/accounts/refresh")
def refresh_accounts():
    """Ask Composio which accounts are connected."""
    return composio.refresh()


@router.get("/api/accounts/apps")
def account_apps():
    """Every service an account can be connected on, for Settings to complete the name."""
    return composio.toolkits()


@router.post("/api/accounts/connect")
def connect_account(body: NewAccount):
    """Start connecting an account. Returns the sign-in page for the owner to open."""
    return composio.connect(body.app, body.name, body.home)


@router.post("/api/accounts/{cid}/refresh")
def reconnect_account(cid: str):
    """Sign in to one account again. Returns the sign-in page for the owner to open."""
    return composio.reconnect(cid)


@router.put("/api/accounts/{cid}/alias")
def rename_account(cid: str, body: Text):
    return composio.rename(cid, body.text)


@router.delete("/api/accounts/{cid}")
def remove_account(cid: str):
    return composio.remove(cid)


@router.put("/api/accounts/user")
def set_accounts_user(body: Text):
    return composio.set_user(body.text)


@router.post("/api/workspaces")
def add_workspace(body: NewWorkspace):
    """Make a workspace from a folder. `setup` in the answer is the thread in which its agent sets it up, if any."""
    if not body.path.strip():
        raise ValueError("a folder path is required")
    project = body.setup and setup.wanted(body.path.strip())  # asked before `.swim/` is made in it
    ws = store.add_workspace(body.path.strip(), (body.name or "").strip() or None, agent_name=body.agent_name)
    directory.start(ws["id"])  # who the owner wrote to, ready for its People
    return {**ws, "setup": setup.start(ws["id"], PORT) if project else None}


@router.post("/api/ws/{wid}/setup")
def set_up(wid: str):
    """Have the workspace's agent read the project again, in a new thread: its knowledge and its launch buttons."""
    return {"thread": setup.start(wid, PORT)}


@router.patch("/api/ws/{wid}")
def patch_workspace(wid: str, body: WorkspacePatch, request: Request):
    changes = body.model_dump()
    if changes["guardian"] is not None:
        if getattr(request.state, "agent", None):
            raise HTTPException(403, "only the owner sets the guardian")
        changes["guardian"] = guardian.clean(changes["guardian"])
    if changes["accountability"] is not None:
        if getattr(request.state, "agent", None):
            raise HTTPException(403, "only the owner sets the day's goals and reminders")
        if wid != "zero":
            raise HTTPException(400, "the day's goals and reminders are set in Settings, for every workspace")
        changes["accountability"] = day.clean(changes["accountability"])
    level = changes.pop("h2h")
    if level is not None:
        if getattr(request.state, "agent", None):
            raise HTTPException(403, "only the owner sets what an agent does in their name")
        try:
            h2h.turn(wid, level)
        except h2h.Error as exc:
            raise HTTPException(400, str(exc))
    if changes["under"] is not None and getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner moves a workspace under Zero or graduates a project")
    ws = store.update_workspace(wid, changes)
    if body.people:  # People turned on: read who the owner wrote to
        directory.start(wid)
    return ws


@router.delete("/api/ws/{wid}")
def remove_workspace(wid: str):
    store.remove_workspace(wid)
    return {"ok": True}
