"""Workspaces and threads, stored as plain files.

A workspace is a folder. Everything Swim owns lives in `<folder>/.swim/`,
which is its own git repo that auto-commits:

    .swim/workspace.json   name, colour, agent settings, resources
    .swim/doctrine.md      the workspace's principles, attached to every thread (the file keeps its old name)
    .swim/knowledge/**/*.md   the knowledge base (folders allowed)
    .swim/threads/*.json   one file per thread (its messages; its plan is task records, see records.py)
    .swim/runs/            agent logs, terminals and their output (not committed)
    .swim/worktrees/       one copy of the folder per thread, when it is a git repo (not committed)

The list of known workspace folders is in `$SWIM_HOME/config.json`
(default `~/.swim`). Zero, workspace 00, is the one workspace that is not a folder the owner
pointed at: it lives inside Swim, in `$SWIM_HOME/zero`. It is always there, it cannot be
removed, and its name is always Zero.
"""
from __future__ import annotations

import json
import mimetypes
import os
import pickle
import re
import secrets
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from . import deps, pulse

BANK = ["#C2F970", "#F72585", "#FBFF12", "#2EC4B6", "#6FFFE9",
        "#F6AE2D", "#B9FAF8", "#7209B7", "#4F772D", "#F95738"]
PANELS = ["tasks", "books", "calendar"]  # the panels a workspace can switch on (`panels` in its workspace.json)
# The parts of a workspace that are on until switched off (`off` in its workspace.json): its knowledge base, its
# specialists (not Main) and its principles. Off, its page and tab are hidden and its agents' prompt leaves it out;
# nothing on disk is touched. Zero keeps them all.
PARTS = ["knowledge", "agents", "principles"]
# Permission modes, from the one that asks most to the one that asks nothing. The owner picks among the last four, the
# notches of the Tools slider (`TOOL_NOTCHES`; `MODE` in web/admin.js names them): Careful ("acceptEdits": edits files,
# asks for the rest), Balanced ("auto": Claude Code's classifier, with Swim's risk hook under it, gate.py), Broad
# ("bypassPermissions": asks only before deleting production data) and Free ("evil": bypassPermissions with no floor at
# all, nothing is ever asked). "plan" and "default" are from before the slider: a workspace set on one keeps it until
# the owner moves the slider: the page no longer offers them.
PERMISSION_MODES = ["plan", "default", "acceptEdits", "auto", "bypassPermissions", "evil"]
TOOL_NOTCHES = PERMISSION_MODES[2:]
ZERO_NAME = "Zero"  # workspace 00 has one name, whatever its workspace.json says
DEFAULT_DOCTRINE = "# Principles\n\nRules every agent follows in this workspace.\n\n- Keep it simple.\n"

lock = threading.RLock()


_HOMES: dict[tuple, Path] = {}


def home() -> Path:
    """Swim's own folder. Asked hundreds of times a refresh: worked out once per value of SWIM_HOME (a test changes it)."""
    raw = os.environ.get("SWIM_HOME", "~/.swim")
    key = (raw, os.environ.get("HOME", ""))  # "~" is the HOME of the moment
    got = _HOMES.get(key)
    if got is None:
        got = _HOMES[key] = Path(raw).expanduser()
    return got


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


_READ: dict[str, tuple] = {}  # a file's path -> (what its stat said, what it held, pickled)
_READ_SIZE = [0]  # bytes kept in _READ
READ_FILE, READ_ALL = 1 << 20, 64 << 20  # the largest file kept, and how much is kept in all, in bytes
RACY = 2_000_000_000  # nanoseconds: a file changed this recently may change again without its stat saying so


def read_json(path: Path, default=None):
    """What a JSON file holds. A page's refresh reads the same files again and again: what a file held is kept until
    its stat changes (date, size, inode), and handed out as a copy each time, so a caller may change what it gets."""
    key = str(path)
    try:
        st = os.stat(key)
    except FileNotFoundError:
        _READ.pop(key, None)
        return default
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    hit = _READ.get(key)
    if hit and hit[0] == stamp:
        return pickle.loads(hit[1])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    # Not kept when just written: on a file system that dates to the second, the next write could look the same.
    if st.st_size <= READ_FILE and time.time_ns() - st.st_mtime_ns > RACY:
        if _READ_SIZE[0] > READ_ALL:
            _READ.clear()
            _READ_SIZE[0] = 0
        blob = pickle.dumps(data, pickle.HIGHEST_PROTOCOL)
        _READ[key] = (stamp, blob)
        _READ_SIZE[0] += len(blob)
    return data


_FOLDERS: dict[str, tuple] = {}  # a folder -> (its stat, when it was last looked at, what was made of its files, pickled)
FOLDER_GLANCE = 10.0  # seconds a folder that kept its stat is trusted without a look at each of its files
_FLIGHTS: dict[str, dict] = {}  # a folder -> the read of it under way (kept_folder): its stat, done, what it made
_FLIGHTS_LOCK = threading.Lock()
FLIGHT_WAIT = 30.0  # seconds a page waits for another's read of the same folder before it reads it itself


def kept_folder(folder: Path, make, shared: bool = False):
    """What `make` reads from a folder's files, kept while the folder keeps its stat. Every file Swim writes is replaced
    whole (write_json), which changes its folder's date, as a file added or removed does: a page's refresh then looks
    at one folder, not at each of its hundreds of files. A file changed in place by someone else is caught within
    FOLDER_GLANCE seconds, when each file's stat is looked at again (`_files`): made again only when one changed. A
    copy each time: the caller may change it; `shared` hands out the one kept instead, for a caller that only reads it
    (a count), and never changes it."""
    key = str(folder)
    try:
        st = os.stat(key)
        stamp = (st.st_mtime_ns, st.st_ino)
    except FileNotFoundError:
        stamp = None
    hit = _FOLDERS.get(key)
    if hit and stamp and hit[0] == stamp:
        if time.monotonic() - hit[1] >= FOLDER_GLANCE:  # a glance at each file: one changed in place is made again
            files = _files(key)
            if files != hit[4]:
                hit = None
            else:
                _FOLDERS[key] = hit = (stamp, time.monotonic(), *hit[2:])
        if hit:
            return hit[3] if shared else pickle.loads(hit[2])
    # One read at a time per folder and stat: the pages that ask meanwhile wait for it and take what it made, rather
    # than reading the same hundreds of files each (a loaded machine then answered every page in minutes).
    with _FLIGHTS_LOCK:
        flight = _FLIGHTS.get(key)
        mine = flight is None or flight["stamp"] != stamp
        if mine:
            flight = _FLIGHTS[key] = {"stamp": stamp, "done": threading.Event(), "blob": None, "error": None}
    if not mine:
        if flight["done"].wait(FLIGHT_WAIT) and flight["error"] is None and flight["blob"] is not None:
            return pickle.loads(flight["blob"])
        return make()  # the read it waited on failed or drags: its own
    try:
        files = _files(key) if stamp else None  # before `make`: a file changed while it reads is caught at the next glance
        data = make()
        blob = pickle.dumps(data, pickle.HIGHEST_PROTOCOL)
        flight["blob"] = blob
        if stamp and time.time_ns() - stamp[0] > RACY and not _racy(files):  # as read_json: not kept when just changed
            _FOLDERS[key] = (stamp, time.monotonic(), blob, pickle.loads(blob) if not shared else data, files)
        else:
            _FOLDERS.pop(key, None)
        return data
    except BaseException as exc:
        flight["error"] = exc
        raise
    finally:
        flight["done"].set()
        with _FLIGHTS_LOCK:
            if _FLIGHTS.get(key) is flight:
                del _FLIGHTS[key]


def _files(folder: str) -> tuple:
    """Each file of a folder with its stat: what kept_folder compares at a glance."""
    out = []
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    st = e.stat()
                except FileNotFoundError:
                    continue
                out.append((e.name, st.st_mtime_ns, st.st_size, st.st_ino))
    except FileNotFoundError:
        return ()
    return tuple(sorted(out))


def _racy(files) -> bool:
    """A file changed this recently may change again without its stat saying so (RACY): what was made is not kept."""
    now = time.time_ns()
    return any(now - f[1] < RACY for f in files or ())


WRITES = [0]  # how many files Swim wrote: what is kept a glance (GLANCE) is kept only while nothing was


def write_atomic(path: Path, text: str) -> None:
    """Write a file whole: a reader sees the old text or the new one, never half of it. Quiet: no page is told.

    A temp name of this writer's own: two threads writing one file at once (usage.json, from every agent
    running) each replace it whole, the last one wins, and neither finds its temp file moved by the other.
    Every file Swim writes whole goes through here."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def write_json(path: Path, data) -> None:
    write_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    _READ.pop(str(path), None)
    _FOLDERS.pop(str(path.parent), None)
    WRITES[0] += 1
    if path.name in ("workspace.json", "config.json"):
        _WORKSPACES.clear()
    pulse.changed(*_whose(path))  # the open pages hear of it (pulse.py)


_ROOTS: dict[str, str] = {}  # a workspace's folder -> its id


def _whose(path: Path) -> tuple[str, str]:
    """The workspace a file of Swim's belongs to, and the thread when it is a thread's: ("", "") when it cannot be said."""
    parts = path.parts
    if ".swim" not in parts[:-1]:
        return "", ""
    i = len(parts) - 1 - parts[::-1].index(".swim")
    root = str(Path(*parts[:i]))
    if root not in _ROOTS:
        _ROOTS.clear()
        _ROOTS.update({e["path"]: e["id"] for e in _load_config()["workspaces"]})
    return _ROOTS.get(root, ""), path.stem if parts[i + 1:-1] == ("threads",) else ""


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "workspace"


def default_agent_name(name: str) -> str:
    """What a workspace's main agent is called unless the owner picks: its name ending in -y (kestrel: Kestrely,
    swim: Swimmy). A short name that ends in a vowel and a consonant doubles the consonant, as a nickname does."""
    base = re.sub(r"[^a-z0-9]+", "", name.lower())
    if not base:
        return "Agenty"
    if base.endswith("y"):
        return base.capitalize()
    if len(base) <= 4 and re.search(r"[aeiou][^aeiouy]$", base):
        base += base[-1]
    return (base + "y").capitalize()


# ---------------------------------------------------------------- registry

def _config_path() -> Path:
    return home() / "config.json"


def _load_config() -> dict:
    return read_json(_config_path(), {"workspaces": []})


def init(self_repo: Path | None = None) -> None:
    """Make sure Zero exists. On the very first run, also add `self_repo` as "Swim"."""
    from . import legacy
    legacy.migrate()  # once a process: what is still under the old name moves first (legacy.py)
    with lock:
        first_run = not _config_path().exists()
        if not any(w["id"] == "zero" for w in _load_config()["workspaces"]):
            add_workspace(home() / "zero", ZERO_NAME, wid="zero")
        if first_run and self_repo and (self_repo / ".git").exists():
            add_workspace(self_repo, "Swim")


_UNREACHABLE: dict[str, float] = {}  # a workspace's folder -> when its workspace.json last could not be read
UNREACHABLE_FOR = 60  # seconds before trying such a folder again


GLANCE = 1.0  # seconds the list is handed out without a look at its files: Swim's own writes forget it (write_json)
_WORKSPACES: dict = {}  # the stats of config.json and of each workspace.json -> the list, pickled, and each one by id


def _stamp(p: str) -> tuple | None:
    try:
        st = os.stat(p)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size, st.st_ino


def _workspaces() -> tuple[bytes, dict[str, bytes]]:
    """The list, kept while config.json and every workspace.json keep their stats: a page's refresh asks for it a hundred
    times or more (each workspace(wid) does), and making it again each time was half a second of /api/state."""
    hit = _WORKSPACES.get(str(_config_path()))  # per Swim home: a test, or SWIM_HOME changed, never sees another's
    if hit and time.monotonic() - hit[5] < GLANCE:  # asked again within the same refresh: no file is looked at
        return hit[1], hit[2]
    own = _stamp(str(_config_path()))
    if hit and hit[0][0] == own:  # config.json the same: its workspaces are the same, only their files are stat'ed
        entries = hit[4]
    else:
        entries = _load_config()["workspaces"]
    stamps = (own, *(_stamp(os.path.join(e["path"], ".swim", "workspace.json")) for e in entries))
    if hit and hit[0] == stamps and time.time() - hit[3] < UNREACHABLE_FOR:
        _WORKSPACES[str(_config_path())] = (*hit[:5], time.monotonic())
        return hit[1], hit[2]
    out = []
    for entry in entries:
        if time.time() - _UNREACHABLE.get(entry["path"], 0) < UNREACHABLE_FOR:
            continue
        try:
            meta = read_json(Path(entry["path"]) / ".swim" / "workspace.json")
        except OSError:  # a cloud drive (Google Drive, iCloud) that cannot hand the file over: skip it for a while
            _UNREACHABLE[entry["path"]] = time.time()
            continue
        if meta is None:
            continue  # folder moved or deleted: skip it, keep the registration
        out.append({**meta, "id": entry["id"], "path": entry["path"], "rename": entry.get("rename", "")})  # rename.py
        if entry["id"] == "zero":
            out[-1]["name"] = ZERO_NAME
    # Zero, the workspaces, then the projects (`under`, the workspace one lives in): a project takes no number of the
    # rail but its workspace's and a letter, "0a", "0b"… under 00, "3a" under 03. One whose workspace is gone (removed,
    # its folder away) or is itself a project counts as a workspace again, until put somewhere.
    homes = {w["id"] for w in out if not w.get("under")}
    for w in out:
        if w.get("under") and (w["under"] not in homes or w["id"] == "zero"):
            del w["under"]
    out.sort(key=lambda w: (w["id"] != "zero", bool(w.get("under"))))
    spaces, nth = [w for w in out if not w.get("under")], {}
    for i, w in enumerate(spaces):
        w["num"] = f"{i:02d}"
    of = {w["id"]: i for i, w in enumerate(spaces)}
    for w in out[len(spaces):]:
        i = nth[w["under"]] = nth.get(w["under"], -1) + 1
        w["num"] = f"{of[w['under']]}" + (chr(ord("a") + i) if i < 26 else "+")
        # A project has no colour of its own: it wears its workspace's (none for Zero, its neutral palette), wherever it
        # shows. Its own file keeps what it had, for the day it graduates.
        w["colour"] = spaces[of[w["under"]]].get("colour")
    for w in out:
        w["agent_name"] = ZERO_NAME if w["id"] == "zero" else (w.get("agent_name") or "").strip() or default_agent_name(w["name"])
    blob = pickle.dumps(out, pickle.HIGHEST_PROTOCOL)
    each = {w["id"]: (pickle.dumps(w, pickle.HIGHEST_PROTOCOL), w["path"], w["agent_name"]) for w in out}  # path and name: asked hundreds of times, no copy needed
    # not kept when a file just changed (it could change again without its stat saying so), nor with one unreachable
    recent = any(s and time.time_ns() - s[0] < RACY for s in stamps)
    if not recent and len(out) == len(entries):
        _WORKSPACES[str(_config_path())] = (stamps, blob, each, time.time(), entries, time.monotonic())
    else:
        _WORKSPACES.pop(str(_config_path()), None)
    return blob, each


def workspaces() -> list[dict]:
    """Registered workspaces, Zero first, each with its number and settings. A copy each time: the caller may change it."""
    return pickle.loads(_workspaces()[0])


def workspaces_stamp() -> bytes:
    """What every workspace.json and config.json say, as one value to compare: it differs once any of them changed."""
    return _workspaces()[0]


def workspace(wid: str) -> dict:
    one = _workspaces()[1].get(wid)
    if one is None:
        raise KeyError(wid)
    return pickle.loads(one[0])


def _one(wid: str) -> tuple:
    """(its settings pickled, its folder, its agent's name): what is asked of a workspace at every turn of a loop."""
    one = _workspaces()[1].get(wid)
    if one is None:
        raise KeyError(wid)
    return one


def agent_name(wid: str) -> str:
    """The name of a workspace's main agent: the owner's pick, else its name ending in -y."""
    try:
        return _one(wid)[2]
    except KeyError:
        return "Main"


def general(wid: str) -> set[str] | None:
    """The general specialists and skills a workspace has ticked in its Preferences, "agent:<id>" and
    "skill:<id>". None is a match for Zero, which has them all. Off in a workspace until ticked there."""
    wid = perimeter(wid)  # a project has what the workspace it is in has
    return None if wid == "zero" else set(workspace(wid).get("general") or [])


def tick_general(wid: str, item: str) -> None:
    """Switch a general specialist or skill on in a workspace: the one it was made or brought in from."""
    on = general(wid)
    if on is not None and item not in on:
        update_workspace(wid, {"general": sorted(on | {item})})


def people_on(wid: str) -> bool:
    """Whether a workspace's agents reach the address book. Off until ticked in its Preferences."""
    wid = perimeter(wid)
    return wid == "zero" or workspace(wid).get("people") is True


def part_on(wid: str, part: str) -> bool:
    """Whether a part of a workspace (PARTS) is on: on until switched off in its Preferences, always in Zero."""
    wid = perimeter(wid)
    return wid == "zero" or part not in (workspace(wid).get("off") or [])


INHERITED = ("accounts", "connections", "keys", "browsers", "tools", "general", "people", "off",
             "permission_mode", "runner", "model", "model_source")  # what a project takes from the workspace it is in


def perimeter(wid: str) -> str:
    """The workspace whose access and settings count for this one: itself, or for a project the workspace it is in."""
    try:
        return workspace(wid).get("under") or wid
    except KeyError:
        return wid


def inherited(ws: dict) -> dict:
    """A workspace as its agents run with it. A project has no settings of its own: while it is in a workspace it takes
    everything from it (access, tool preferences, model, runner, parts), whatever its own file still says from before;
    graduated, its own count again. Only an agent's run reads this: the mail, the calendar and the routines read a
    workspace's own lists, so a project never becomes a second reader of Zero's mailboxes."""
    up = ws.get("under")
    if not up:
        return ws
    try:
        parent = workspace(up)
    except KeyError:
        return ws
    out = {**ws, **{k: parent.get(k) for k in INHERITED if k in parent}}
    for k in INHERITED:
        if k not in parent:
            out.pop(k, None)
    if up == "zero":  # Zero's own are the global ones (Settings): "" follows them
        out.update({"permission_mode": "", "runner": "", "model": "", "model_source": ""})
    return out


def is_project(wid: str) -> bool:
    """Whether it is a project (`under` in workspace.json, the workspace it lives in): the same folder and `.swim/` as a
    workspace, with no place on the rail and no settings of its own. Its workspace lists it; graduating it takes the
    line out, nothing moves."""
    try:
        return bool(workspace(wid).get("under"))
    except KeyError:
        return False


def state_dir(wid: str) -> Path:
    return Path(_one(wid)[1]) / ".swim"


def add_workspace(folder: str | Path, name: str | None = None, wid: str | None = None, agent_name: str | None = None) -> dict:
    """Make a workspace from a folder. Only `.swim/` inside it is ever written."""
    with lock:
        root = Path(folder).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        cfg = _load_config()
        for entry in cfg["workspaces"]:
            if Path(entry["path"]) == root:
                return workspace(entry["id"])
        sd = root / ".swim"
        meta = read_json(sd / "workspace.json") or {}
        moved = next((e for e in cfg["workspaces"] if meta.get("id") and e["id"] == meta["id"]
                      and not (Path(e["path"]) / ".swim" / "workspace.json").exists()), None)
        if moved is not None:  # the folder of a workspace, moved or renamed: the same workspace, at its new place
            moved["path"] = str(root)
            write_json(_config_path(), cfg)
            return workspace(moved["id"])
        name = name or meta.get("name") or root.name
        taken = {e["id"] for e in cfg["workspaces"]}
        wid = wid or meta.get("id") or slug(name)
        base, n = wid, 2
        while wid in taken:
            wid, n = f"{base}-{n}", n + 1
        colour = meta.get("colour")
        if colour is None and wid != "zero":
            colour = BANK[len([t for t in taken if t != "zero"]) % len(BANK)]
        meta = {
            "permission_mode": "", "model": "", "model_source": "", "resources": [], "created": now(),
            **meta, "id": wid, "name": name, "colour": colour,
        }
        if (agent_name or "").strip():
            meta["agent_name"] = agent_name.strip()[:30]
        for d in ("threads", "knowledge", "runs"):
            (sd / d).mkdir(parents=True, exist_ok=True)
        write_json(sd / "workspace.json", meta)
        if not (sd / "doctrine.md").exists():
            (sd / "doctrine.md").write_text(DEFAULT_DOCTRINE, encoding="utf-8")
        if not (sd / ".gitignore").exists():
            (sd / ".gitignore").write_text("runs/\nworktrees/\nuploads/\n*.tmp\n", encoding="utf-8")
        if not (sd / ".git").exists():
            _git(sd, "init", "-q")
        _exclude_from_host(root)
        cfg["workspaces"].append({"id": wid, "path": str(root)})
        write_json(_config_path(), cfg)
        commit(wid, "Create workspace")
        commit(wid, "Create workspace: principles", VERSIONED)
        return workspace(wid)


def remove_workspace(wid: str) -> None:
    """Forget a workspace. The folder and its `.swim/` are left untouched."""
    if wid == "zero":
        raise ValueError("Zero cannot be removed")
    with lock:
        cfg = _load_config()
        cfg["workspaces"] = [e for e in cfg["workspaces"] if e["id"] != wid]
        write_json(_config_path(), cfg)


def update_workspace(wid: str, changes: dict) -> dict:
    allowed = {"name", "permission_mode", "runner", "model", "model_source", "resources", "shortcuts", "tools", "keys", "connections",
               "accounts", "browsers", "panels", "off", "general", "people", "mail_about", "guardian", "calendars", "accountability", "agent_name", "buildhost", "h2h", "h2h_since", "under"}
    if wid == "zero" and changes.get("agent_name") not in (None, "", ZERO_NAME):
        raise ValueError("Zero's agent is always Zero")
    if changes.get("agent_name") is not None:
        changes = {**changes, "agent_name": changes["agent_name"].strip()[:30]}  # "" goes back to the default
    colour = changes.get("colour")  # "#RRGGBB", or "" for no colour (the neutral palette)
    if colour and not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
        raise ValueError("a colour is written #RRGGBB")
    if wid == "zero" and changes.get("name") not in (None, ZERO_NAME):
        raise ValueError("Zero keeps its name")
    with lock:
        path = state_dir(wid) / "workspace.json"
        meta = read_json(path)
        was = meta.get("under") or ""
        meta.update({k: v for k, v in changes.items() if k in allowed and v is not None})
        if wid == "zero":
            meta["name"] = ZERO_NAME
        if colour is not None:
            meta["colour"] = colour.upper() or None
        if meta["permission_mode"] not in ("", *PERMISSION_MODES):  # "" follows the global preference
            raise ValueError("unknown permission mode")
        if meta.get("h2h") not in (None, "", "off", "drafts"):  # what its agent does toward people (h2h.py, which sets it)
            raise ValueError("unknown H2H level")
        if meta.get("runner") not in (None, "", "claude", "codex"):  # "" follows Zero's (runners.RUNNERS)
            raise ValueError("unknown runner")
        up = meta.get("under") or ""
        if up and up != was:  # moved into a workspace: any one, but never a project into a project
            every = {w["id"]: w for w in workspaces()}
            if wid == "zero":
                raise ValueError("Zero is never a project")
            if up == wid or up not in every:
                raise ValueError("a project lives in one of the workspaces")
            if every[up].get("under"):
                raise ValueError(f"{every[up]['name']} is a project itself: a project lives in a workspace")
            if any(w.get("under") == wid for w in every.values()):
                raise ValueError("this workspace has projects of its own: graduate or move them first")
        if not up:
            meta.pop("under", None)  # graduated: a workspace again, as it was on disk all along
        elif meta.get("accounts"):  # a project has no communication of its own
            raise ValueError("a project has no accounts of its own: untick them in its Preferences → Access first, or keep it a workspace")
        if set(meta.get("panels", [])) - set(PANELS):
            raise ValueError("unknown panel")
        if set(meta.get("off", [])) - set(PARTS):
            raise ValueError("unknown part")
        if wid == "zero" and meta.get("off"):
            raise ValueError("Zero keeps every part")
        if not all(x.startswith(("agent:", "skill:")) for x in meta.get("general", [])):
            raise ValueError("general holds agent:<id> or skill:<id>")
        if not isinstance(meta.get("people", False), bool):
            raise ValueError("people is true or false")
        write_json(path, meta)
    commit(wid, "Update workspace settings")
    return workspace(wid)


def _exclude_from_host(root: Path) -> None:
    """If the host folder is a git repo, hide `.swim/` from it without touching tracked files."""
    if not (root / ".git").is_dir():
        return
    exclude = root / ".git" / "info" / "exclude"
    text = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if ".swim/" not in text.split():
        exclude.parent.mkdir(exist_ok=True)
        exclude.write_text(text + ("" if text.endswith("\n") or not text else "\n") + ".swim/\n", encoding="utf-8")


def _git(sd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "user.name=Swim", "-c", "user.email=swim@localhost",
         "-c", "commit.gpgsign=false", *args],
        cwd=sd, capture_output=True, check=False,
    )


VERSIONED = ("knowledge", "doctrine.md")  # what kbhistory.py keeps a history of: committed apart, each change with who made it


def commit(wid: str, message: str, paths: tuple[str, ...] = ()) -> None:
    """Auto-commit the workspace state. Never fails the caller. The knowledge base and the principles (`VERSIONED`)
    are left to their own commits: a writer names them in `paths`, and a turn's edits are stamped with its thread
    when it ends (kbhistory.stamp), so a change there is never swept into a commit about something else."""
    try:
        sd = state_dir(wid)
        with lock:
            if paths:
                for p in paths:  # one at a time: a path git knows nothing of fails the whole command
                    _git(sd, "add", "-A", "--", p)
                staged = _git(sd, "diff", "--cached", "--name-only", "-z", "--", *paths).stdout.decode("utf-8", "replace")
                names = [n for n in staged.split("\0") if n]
                if names:
                    _git(sd, "commit", "-q", "-m", message, "--", *names)
            else:
                _git(sd, "add", "-A", "--", ".", *(f":(exclude){v}" for v in VERSIONED))
                _git(sd, "commit", "-q", "-m", message)
    except Exception:
        pass


# ----------------------------------------------------------------- threads

def _thread_path(wid: str, tid: str) -> Path:
    if not re.fullmatch(r"[0-9a-z-]+", tid):
        raise KeyError(tid)
    return state_dir(wid) / "threads" / f"{tid}.json"


# What a turn says many times a second (the reply as it is written, what the agent is doing) is kept here, not in the
# thread's file: writing the whole conversation twice a second made every open window read everything again. A read of
# the thread lays it over the file (`_lay`); the pages are sent it through the pulse (`pulse.live`) and change that one
# message. It reaches the file at the thread's next save, and at least every LIVE_SAVE seconds (a crash loses no more).
LIVE_FIELDS = ("draft", "activity")
LIVE_SAVE = 10.0  # seconds between two saves of what a turn says as it goes
_LIVE: dict[tuple[str, str], dict] = {}  # (workspace, thread) -> the fields said since the file was last saved
_LIVE_SAVED: dict[tuple[str, str], float] = {}  # (workspace, thread) -> when what it said was last saved
_live_lock = threading.Lock()


def _lay(wid: str, t: dict) -> dict:
    over = _LIVE.get((wid, t.get("id", "")))
    return {**t, **over} if over else t  # a new dict: `t` may be one kept and shared (thread_heads(shared=True))


def live(wid: str, tid: str, **fields) -> None:
    """Say what a running turn is doing (`draft`, `activity`), without writing the thread's file each time."""
    key = (wid, tid)
    with _live_lock:
        _LIVE.setdefault(key, {}).update(fields)
        due = time.monotonic() - _LIVE_SAVED.get(key, 0.0) >= LIVE_SAVE
        if due:
            _LIVE_SAVED[key] = time.monotonic()
    if due:  # the first word of a turn, then every LIVE_SAVE seconds: a page that reads the file sees it
        try:
            update_thread(wid, tid)
        except KeyError:
            pass
    pulse.live(wid, tid, {k: v for k, v in fields.items() if k in LIVE_FIELDS})


def said() -> dict[tuple[str, str], dict]:
    """What each running turn said that is not in its thread's file yet: (workspace, thread) -> those fields."""
    with _live_lock:
        return {k: dict(v) for k, v in _LIVE.items()}


def get_thread(wid: str, tid: str) -> dict:
    t = read_json(_thread_path(wid, tid))
    if t is None:
        raise KeyError(tid)
    return _lay(wid, t)


def save_thread(t: dict) -> None:
    key = (t["workspace"], t["id"])
    write_json(_thread_path(*key), t)
    with _live_lock:  # what was said is in the file now, or was replaced by what the caller saved (the turn's end)
        _LIVE.pop(key, None)


def _written(p: Path) -> int:
    try:
        return os.stat(p).st_mtime_ns
    except FileNotFoundError:
        return 0


def _newest(found: list[tuple[int, dict]]) -> list[dict]:
    """Threads newest first. `updated` counts whole seconds: two threads written in the same second are put in the order
    their files were written (to the nanosecond), never in the order the disk happens to list them."""
    found.sort(key=lambda x: (x[1]["updated"], x[0]), reverse=True)
    return [t for _, t in found]


def list_threads(wid: str) -> list[dict]:
    out = []
    for p in (state_dir(wid) / "threads").glob("*.json"):
        t = read_json(p)
        if t:
            out.append((_written(p), _lay(wid, t)))
    return _newest(out)


_HEADS: dict[str, tuple] = {}
PREVIEW = 2000  # characters of the last message a head keeps: a row shows 200 of it  # a thread file's path -> (its stamp as read_json keeps it, its head, pickled)


def thread_heads(wid: str, shared: bool = False) -> list[dict]:
    """The workspace's threads as a list or the rail shows them, newest first: each thread whole but its messages,
    of which only the last is kept, cut short, and `count`, how many there are. A thread grows with every message and the
    rail asks at each refresh: copying every conversation whole to count what is unread was most of /api/state.
    `shared` hands out the heads as kept, never to be changed."""
    folder = state_dir(wid) / "threads"
    # what a turn says now, over what was saved. `shared`: the heads as kept, for a caller that only counts (the rail)
    return [_lay(wid, t) for t in kept_folder(folder, lambda: _heads(wid), shared)]


def _heads(wid: str) -> list[dict]:
    """Each thread file read as a head, newest first (thread_heads)."""
    out = []
    for p in (state_dir(wid) / "threads").glob("*.json"):
        key = str(p)
        try:
            st = os.stat(key)
        except FileNotFoundError:
            continue
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        hit = _HEADS.get(key)
        if hit and hit[0] == stamp:
            out.append((st.st_mtime_ns, pickle.loads(hit[1])))
            continue
        t = read_json(p)
        if not t:
            continue
        messages = t.get("messages") or []
        last = [{k: m[k] for k in ("id", "who", "role", "time") if k in m} | {"text": (m.get("text") or "")[:PREVIEW]}
                for m in messages[-1:]]  # what a row shows of it: a reply carries much more (its sources, files, cards)
        head = {**t, "messages": last, "count": len(messages)}
        if time.time_ns() - st.st_mtime_ns > RACY:  # as read_json: not kept when just written
            _HEADS[key] = (stamp, pickle.dumps(head, pickle.HIGHEST_PROTOCOL))
        out.append((st.st_mtime_ns, head))
    return _newest(out)


def create_thread(wid: str, text: str, parent: str | None = None, files: list[dict] | None = None,
                  model: str = "", effort: str = "", who: str = "You", origin: str | None = None,
                  agent_id: str = "", mail: str = "", empty: bool = False, background: bool = False) -> dict:
    """Start a thread. With `parent`, it is a sub-thread: its branch starts from the parent's.
    `mail` is the mail conversation it was started about (mail.py): archiving the thread archives it too.

    `who` wrote its first message: the owner, or Swim for a thread it opens itself (setup.py).
    `origin` is the thread of Zero it was started from, Zero's power to start work in any project:
    each of the two threads keeps a link to the other.
    `empty`: no first message yet, the owner is about to say it out loud (voice.py).
    `background`: a thread where only agents talk (one an agent started, one the clock opened): out of the owner's
    lists until it needs them (`quiet`)."""
    with lock:
        if parent:
            get_thread(wid, parent)  # KeyError if there is no such thread
        if origin:
            if wid == "zero":
                raise ValueError("a thread started from Zero goes to another project")
            source = get_thread("zero", origin)  # KeyError unless it is a thread of Zero
        first = text.strip().splitlines()[0] if text.strip() else (files[0]["name"] if files else "New thread")
        tid = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        t = {
            "id": tid,
            "workspace": wid,
            "title": first[:70] + ("…" if len(first) > 70 else ""),
            "created": now(), "updated": now(),
            "messages": [],
            "session_id": None, "run": None, "activity": "",
            "unread": False, "needs_you": False, "archived": False,
            "parent": parent or None, "branch": _open_branch(wid, tid, parent), "merged": None,
            "model": model,  # "" follows the workspace; otherwise the model the owner picked for this thread
            "effort": effort,  # "" lets Claude Code choose
            "agent_id": agent_id,  # "" is Main; otherwise the specialist the thread is with (agents.py)
        }
        if mail:
            t["mail"] = mail
        if background:
            t["background"] = True
        if origin:
            t["origin"] = origin
            update_thread("zero", origin, started=[*(source.get("started") or []), {"workspace": wid, "id": tid}])
        save_thread(t)
        if empty:
            return t
        return add_message(wid, t["id"], who, "user", text, pending=True, files=files)


def quiet(t: dict) -> bool:
    """A background thread that needs nothing of the owner now: no card to answer, nothing blocked, no error, no
    approval waiting. It shows in no list of the owner's but under its parent thread, on its agent's page and in a
    search; the moment it needs them it shows like any thread, and goes back once answered."""
    return bool(t.get("background") and not t.get("needs_you") and not any(not a.get("decision") for a in t.get("approvals") or []))


def add_message(wid: str, tid: str, who: str, role: str, text: str, pending: bool = False,
                files: list[dict] | None = None, extra: dict | None = None) -> dict:
    with lock:
        t = get_thread(wid, tid)
        msg = {"id": len(t["messages"]) + 1, "who": who, "role": role, "text": text, "time": now(), **(extra or {})}
        if files:
            msg["files"] = files
        if pending:
            msg["pending"] = True  # not yet sent to the agent
        t["messages"].append(msg)
        t["updated"] = now()
        if role == "user":
            t["needs_you"] = False
            t["archived"] = False
        save_thread(t)
    commit(wid, f"{who}: {t['title']}")
    return t


# ---------------------------------------------------------------- uploads
# Documents the owner pastes or drops into the chat. They are kept in `.swim/uploads/<id>/`,
# out of the workspace's own history, and handed to the agent by path.

UPLOAD_MAX = 50 * 1024 * 1024


def _upload_dir(wid: str) -> Path:
    return state_dir(wid) / "uploads"


def ignore(wid: str, line: str) -> None:
    """Keep something of `.swim/` out of the workspace's own history."""
    with lock:
        path = state_dir(wid) / ".gitignore"
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if line not in text.split():
            path.write_text(text + ("" if text.endswith("\n") or not text else "\n") + line + "\n", encoding="utf-8")


def save_upload(wid: str, name: str, data: bytes, kind: str = "") -> dict:
    name = re.sub(r"[\\/\x00-\x1f]", "_", Path(name or "").name).strip(" .") or "pasted"
    if not data:
        raise ValueError("empty file")
    if len(data) > UPLOAD_MAX:
        raise ValueError(f"a file is at most {UPLOAD_MAX // (1024 * 1024)} MB")
    ignore(wid, "uploads/")
    uid = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
    folder = _upload_dir(wid) / uid
    folder.mkdir(parents=True)
    (folder / name).write_bytes(data)
    return {"id": uid, "name": name, "size": len(data), "type": kind or ""}


def upload_path(wid: str, uid: str) -> Path:
    """The file of an upload. KeyError if there is none."""
    if not re.fullmatch(r"[0-9a-z-]+", uid):
        raise KeyError(uid)
    found = [p for p in (_upload_dir(wid) / uid).glob("*") if p.is_file()]
    if not found:
        raise KeyError(uid)
    return found[0]


def get_upload(wid: str, uid: str) -> dict:
    p = upload_path(wid, uid)
    return {"id": uid, "name": p.name, "size": p.stat().st_size, "type": mimetypes.guess_type(p.name)[0] or ""}


def update_thread(wid: str, tid: str, **changes) -> dict:
    with lock:
        t = get_thread(wid, tid)
        t.update(changes)
        if "title" in changes:
            t["named"] = True  # the owner's title: Swim no longer names the thread (titles.py renames by save_thread)
        save_thread(t)
        return t


# ------------------------------------------- thread branches and worktrees
#
# When the workspace folder is a git repo, every thread works on its own branch,
# `swim/<thread id>`, checked out in its own worktree, `.swim/worktrees/<id>/`.
# The agent runs there, so the folder itself only changes when the owner merges.
# A sub-thread's branch starts from its parent's and merges back into it.
# Branch names stay flat: git cannot hold both `swim/a` and `swim/a/b`.
# These branches are the one thing Swim writes in the host repo.

def _hgit(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "commit.gpgsign=false", *args],
                          cwd=cwd, capture_output=True, text=True, check=False)


_ASKED: dict[str, tuple] = {}  # a repo's folder -> (its refs' dates, {a question: git's answer})


_LOOK: ContextVar[dict | None] = ContextVar("_LOOK", default=None)  # within one_look: what git and the refs said, this request


@contextmanager
def one_look():
    """Within it, the repos' branches are looked at once and each git question asked once: a request that lists
    every project's threads (Zero's) asked the same ones dozens of times, each walking .git/refs again. What changes
    meanwhile shows at the next request."""
    token = _LOOK.set({})
    try:
        yield
    finally:
        _LOOK.reset(token)


def _refs(root: Path, *more: str) -> tuple | None:
    look = _LOOK.get()
    if look is not None:
        k = ("refs", str(root), more)
        if k not in look:
            look[k] = _refs_now(root, *more)
        return look[k]
    return _refs_now(root, *more)


def _refs_now(root: Path, *more: str) -> tuple | None:
    """The dates of what holds a repo's branches: any commit, branch made or switch changes one. None when it cannot be
    told (the folder's .git is a file, as in a worktree) or when one changed too recently to tell the next change apart.
    `more` are other folders of refs/ to watch too ("remotes": a fetch)."""
    dot = root / ".git"
    if not dot.is_dir():
        return None
    places = [str(dot / "HEAD"), str(dot / "packed-refs"), str(dot / "reftable"),
              *(d for sub in ("heads", *more) for d, _, _ in os.walk(dot / "refs" / sub))]
    dates = []
    for place in places:
        try:
            dates.append(os.stat(place).st_mtime_ns)
        except OSError:
            dates.append(0)
    return None if time.time_ns() - max(dates) < RACY else tuple(dates)


def _asked(root: Path, *args: str) -> str:
    """What git prints for a question whose answer only the branches change, kept until they move: a page's refresh
    asks the same ones each time, and each costs a process."""
    stamp = _refs(root)
    if stamp is None:
        look = _LOOK.get()
        if look is None:
            return _hgit(root, *args).stdout
        k = ("git", str(root), args)
        if k not in look:
            look[k] = _hgit(root, *args).stdout
        return look[k]
    kept = _ASKED.get(str(root))
    if not kept or kept[0] != stamp:
        kept = _ASKED[str(root)] = (stamp, {})
    if args not in kept[1]:
        kept[1][args] = _hgit(root, *args).stdout
    return kept[1][args]


def _ident(cwd: Path) -> list[str]:
    """The owner's git identity if they have one, else Swim's."""
    if _hgit(cwd, "config", "user.email").stdout.strip():
        return []
    return ["-c", "user.name=Swim", "-c", "user.email=swim@localhost"]


def _repo(wid: str) -> Path | None:
    """The workspace folder if it is a git repo with at least one commit."""
    root = Path(workspace(wid)["path"])
    if (root / ".git").exists() and _hgit(root, "rev-parse", "-q", "--verify", "HEAD").returncode == 0:
        return root
    return None


def remote_url(url: str) -> str | None:
    """A remote's address as a web page: git@host:o/r.git and ssh://git@host/o/r become https://host/o/r."""
    url = url.strip()
    m = re.match(r"^(?:ssh://)?[\w.-]+@([^:/]+)[:/](?:\d+/)?(.+?)(?:\.git)?/?$", url) or \
        re.match(r"^(?:https?|git)://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+?)(?:\.git)?/?$", url)
    return f"https://{m.group(1)}/{m.group(2)}" if m else None


_GIT_INFO: dict[str, tuple] = {}


def git_info(path: str) -> dict | None:
    """The branch a folder is on and the web page of its remote (origin first), or None outside git.
    Kept until .git/HEAD or .git/config changes: the page asks every few seconds."""
    root = Path(path)
    dot = root / ".git"
    if not dot.exists():
        return None
    key = tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in (dot / "HEAD", dot / "config")) if dot.is_dir() else None
    if key and _GIT_INFO.get(path, (None,))[0] == key:
        return {**_GIT_INFO[path][1], **_sync(root)}
    branch = _hgit(root, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip() \
        or _hgit(root, "rev-parse", "--short", "HEAD").stdout.strip()
    names = _hgit(root, "remote").stdout.split()
    name = "origin" if "origin" in names else (names[0] if names else "")
    url = remote_url(_hgit(root, "remote", "get-url", name).stdout) if name else None
    info = {"branch": branch, "remote": url, "host": urlparse(url).hostname if url else None}
    if key:
        _GIT_INFO[path] = (key, info)
    return {**info, **_sync(root)}


_SYNC: dict[str, tuple] = {}
_FETCHED: dict[str, float] = {}
SYNC_TTL = 10  # seconds a count is kept: the page asks every few seconds
FETCH_EVERY = 300  # seconds between quiet fetches of the upstream


def _fetch(root: Path) -> None:
    """Fetch the branch's remote in the background, never asking for a password: only refs/remotes change."""
    try:
        subprocess.run(["git", "fetch", "-q", "--no-tags"], cwd=root, capture_output=True, timeout=60, check=False,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": os.environ.get(
                           "GIT_SSH_COMMAND", "ssh -o BatchMode=yes")})
    except (OSError, subprocess.TimeoutExpired):
        pass
    _SYNC.pop(str(root), None)


def _sync(root: Path) -> dict:
    """How many commits the branch has to push (ahead) and to pull (behind) against its upstream; {} without one.
    Compared with what the last fetch saw, so the remote is fetched quietly every few minutes."""
    path, now = str(root), time.time()
    if now - _FETCHED.get(path, 0) > FETCH_EVERY:
        _FETCHED[path] = now
        if _hgit(root, "rev-parse", "-q", "--verify", "@{u}").returncode == 0:
            threading.Thread(target=_fetch, args=(root,), daemon=True).start()
    stamp, hit = _refs(root, "remotes"), _SYNC.get(path)
    if hit and (hit[2] == stamp if stamp else now - hit[0] < SYNC_TTL):
        return hit[1]
    r = _hgit(root, "rev-list", "--left-right", "--count", "HEAD...@{u}")
    parts = r.stdout.split()
    out = {"ahead": int(parts[0]), "behind": int(parts[1])} if r.returncode == 0 and len(parts) == 2 else {}
    _SYNC[path] = (now, out, stamp)
    return out


def branches(wid: str) -> list[str]:
    """The workspace folder's local branches the owner can switch to: threads' branches are left out."""
    root = Path(workspace(wid)["path"])
    if not (root / ".git").exists():
        return []
    out = _hgit(root, "for-each-ref", "--sort=-committerdate", "--format=%(refname:short)", "refs/heads").stdout.split()
    return [b for b in out if not b.startswith("swim/")]


def switch_branch(wid: str, name: str) -> dict | None:
    """Check out another branch in the workspace folder, on the owner's click. Git refuses when it would lose changes."""
    if name not in branches(wid):
        raise ValueError(f"No branch {name} to switch to.")
    root = Path(workspace(wid)["path"])
    r = _hgit(root, "switch", "-q", name)
    if r.returncode != 0:
        raise ValueError(f"Could not switch to {name}: {r.stderr.strip()}")
    return git_info(str(root))


def sync_branch(wid: str, op: str) -> dict | None:
    """Pull (fast-forward only) or push the workspace folder's branch, on the owner's click.
    Never asks for a password and never forces: git's refusal comes back as the error."""
    root = Path(workspace(wid)["path"])
    info = git_info(str(root))
    if not info or not info.get("branch"):
        raise ValueError("The workspace folder is not on a branch.")
    upstream = _hgit(root, "rev-parse", "-q", "--verify", "@{u}").returncode == 0
    remotes = _hgit(root, "remote").stdout.split()
    if op == "pull":
        if not upstream:
            raise ValueError(f"{info['branch']} has no remote branch to pull from.")
        args = ["pull", "--ff-only", "-q"]
    elif op == "push":
        if not upstream and not remotes:
            raise ValueError("This folder has no remote to push to.")
        args = ["push", "-q"] if upstream else ["push", "-q", "-u", "origin" if "origin" in remotes else remotes[0], "HEAD"]
    else:
        raise ValueError("unknown operation")
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=120, check=False,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0",
                                "GIT_SSH_COMMAND": os.environ.get("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")})
    except subprocess.TimeoutExpired:
        raise ValueError(f"git {op} took more than 2 minutes and was stopped.")
    if r.returncode != 0:
        raise ValueError(f"git {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    _SYNC.pop(str(root), None)
    return git_info(str(root))


def _open_branch(wid: str, tid: str, parent: str | None) -> str | None:
    root = _repo(wid)
    if root is None:
        return None
    base = "HEAD"
    if parent:
        p = get_thread(wid, parent)
        if p.get("branch"):
            commit_work(wid, p, f"Before sub-thread {tid}")  # the child starts from what the parent has now
            base = p["branch"]
    branch = f"swim/{tid}"
    return branch if _hgit(root, "branch", "--no-track", branch, base).returncode == 0 else None


def _worktree(wid: str, tid: str) -> Path:
    return state_dir(wid) / "worktrees" / tid


def thread_dir(wid: str, t: dict) -> Path:
    """Where the thread's agent works: its worktree, made on first use, or the folder itself."""
    root = Path(workspace(wid)["path"])
    if not t.get("branch"):
        return root
    wt = _worktree(wid, t["id"])
    with lock:
        if (wt / ".git").exists():
            if _hgit(wt, "rev-parse", "--git-dir").returncode != 0:  # the workspace folder was moved
                _hgit(root, "worktree", "repair", str(wt))
            return wt
        ignore = root / ".swim" / ".gitignore"
        text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
        if "worktrees/" not in text.split():
            ignore.write_text(text + ("" if text.endswith("\n") or not text else "\n") + "worktrees/\n", encoding="utf-8")
            commit(wid, "Ignore thread worktrees")
        _hgit(root, "worktree", "prune")
        if not _has_branch(root, t["branch"]):  # given back when the thread was archived (release): it starts again from where it merges
            into = _target(wid, t)[0]
            _hgit(root, "branch", "--no-track", t["branch"], into if _has_branch(root, into) else "HEAD")
        r = _hgit(root, "worktree", "add", str(wt), t["branch"])
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "git worktree add failed")
    deps.bring(root, wt)  # its installed dependencies and .env, which git does not carry
    return wt


def _has_branch(root: Path, branch: str) -> bool:
    return _hgit(root, "rev-parse", "-q", "--verify", f"refs/heads/{branch}").returncode == 0


def release(wid: str, tid: str) -> bool:
    """Give back what an archived thread holds in git, its worktree and its branch: each one is a copy of the folder
    on disk, and every git command walks them all. Only when nothing would be lost: the thread is at rest, all its
    work is merged where it merges (what was not committed yet is committed first, and counts), and no sub-thread
    still merges into its branch. The thread keeps its branch's name: a reply makes both again (thread_dir).
    What git ignores in the worktree (installed dependencies, a copied .env) goes with it. True when something was removed."""
    with lock:
        t = get_thread(wid, tid)
        if not t.get("branch") or not t.get("archived") or t.get("run"):
            return False
        root, wt = Path(workspace(wid)["path"]), _worktree(wid, tid)
        there = _has_branch(root, t["branch"])
        if not there and not wt.exists():
            return False
        if any(k.get("parent") == tid and k.get("branch") and _has_branch(root, k["branch"]) for k in list_threads(wid)):
            return False
        if there:
            commit_work(wid, t, f"{agent_name(wid)}: {t['title']}")
            ahead = _hgit(root, "rev-list", "--count", f"{_target(wid, t)[0]}..{t['branch']}")
            if ahead.returncode != 0 or ahead.stdout.strip() != "0":
                return False
        if wt.exists():
            _hgit(root, "worktree", "remove", "--force", str(wt))
            shutil.rmtree(wt, ignore_errors=True)  # what git would not remove: a folder it no longer knows as a worktree
        _hgit(root, "worktree", "prune")
        if there:
            _hgit(root, "branch", "-D", t["branch"])
        return True


def delete_thread(wid: str, tid: str) -> None:
    """Remove a thread and what it holds: its worktree, its branch with the work not merged, its projections and
    its file. Refused while it runs or a sub-thread still merges into it. The records that point to it are the
    caller's (routes/threads.py)."""
    with lock:
        t = get_thread(wid, tid)
        if t.get("run"):
            raise ValueError(f"{agent_name(wid)} is still working here. Stop it first.")
        if any(k.get("parent") == tid for k in list_threads(wid)):
            raise ValueError("This thread has sub-threads. Delete or archive them first.")
        root, wt = Path(workspace(wid)["path"]), _worktree(wid, tid)
        if t.get("branch"):
            if wt.exists():
                _hgit(root, "worktree", "remove", "--force", str(wt))
                shutil.rmtree(wt, ignore_errors=True)
            _hgit(root, "worktree", "prune")
            if _has_branch(root, t["branch"]):
                _hgit(root, "branch", "-D", t["branch"])
        shutil.rmtree(state_dir(wid) / "projections" / tid, ignore_errors=True)
        (state_dir(wid) / "history" / f"{tid}.md").unlink(missing_ok=True)
        _thread_path(wid, tid).unlink(missing_ok=True)
    pulse.changed(wid, tid)


def head(wid: str, t: dict) -> str | None:
    """The last commit of the thread's worktree, or None when it has none."""
    wt = _worktree(wid, t["id"])
    if not t.get("branch") or not (wt / ".git").exists():
        return None
    return _hgit(wt, "rev-parse", "HEAD").stdout.strip() or None


CHANGED_MAX = 200  # files listed for one turn


def changes(wid: str, t: dict, since: str | None) -> dict | None:
    """What the thread's branch changed since a commit: {"from", "to", "files": [{path, add, del}]}, or None."""
    now = head(wid, t)
    if not since or not now or now == since:
        return None
    out = _hgit(_worktree(wid, t["id"]), "diff", "--numstat", "--no-renames", f"{since}..{now}").stdout
    files = []
    for line in out.splitlines():
        add, rem, path = (line.split("\t", 2) + ["", ""])[:3]
        if path and not path.startswith(".swim/"):
            files.append({"path": path, "add": int(add) if add.isdigit() else None, "del": int(rem) if rem.isdigit() else None})
    return {"from": since, "to": now, "files": files[:CHANGED_MAX], "more": max(0, len(files) - CHANGED_MAX)} if files else None


SHA_RE = re.compile(r"^[0-9a-f]{7,64}$")


def diff(wid: str, t: dict, since: str, to: str, path: str) -> str:
    """One file's diff between two commits of the thread's worktree."""
    if not SHA_RE.match(since) or not SHA_RE.match(to):
        raise ValueError("not a commit")
    wt = _worktree(wid, t["id"])  # gone once the thread is archived and merged (release): its commits are in the folder's repo
    out = _hgit(wt if wt.exists() else Path(workspace(wid)["path"]), "diff", "--no-color", "--no-renames", f"{since}..{to}", "--", path)
    if out.returncode:
        raise ValueError(out.stderr.strip() or "no such diff")
    return out.stdout[:400_000]


def commit_work(wid: str, t: dict, message: str) -> None:
    """Commit everything in the thread's worktree to its branch. Never fails the caller."""
    try:
        wt = _worktree(wid, t["id"])
        if t.get("branch") and (wt / ".git").exists():
            _hgit(wt, "add", "-A")
            _hgit(wt, *_ident(wt), "commit", "-q", "--no-verify", "-m", message)
    except Exception:
        pass


def _head(wid: str) -> str:
    """The branch the workspace folder is on."""
    return _asked(Path(workspace(wid)["path"]), "symbolic-ref", "-q", "--short", "HEAD").strip() or "HEAD"


def _target(wid: str, t: dict, head: str | None = None) -> tuple[str, dict | None]:
    """Where the thread's branch merges: (branch name, parent thread or None for the folder).
    `head` is the folder's branch when the caller already knows it: asking git costs a process."""
    parent = read_json(_thread_path(wid, t["parent"])) if t.get("parent") else None
    if parent and parent.get("branch"):
        return parent["branch"], parent
    return head or _head(wid), None


def work(wid: str, t: dict) -> dict | None:
    """The thread's branch, where it merges and how many commits it has waiting."""
    if not t.get("branch"):
        return None
    into, _ = _target(wid, t)
    count = _asked(Path(workspace(wid)["path"]), "rev-list", "--count", f"{into}..{t['branch']}").strip()
    return {"branch": t["branch"], "into": into, "ahead": int(count) if count.isdigit() else 0,
            "merged": t.get("merged")}


def unmerged(wid: str, threads: list[dict]) -> set[str]:
    """The threads whose branch holds commits not merged where it merges: one git call per place they merge into."""
    by_into: dict[str, list[dict]] = {}
    head = ""  # the folder's branch, asked once: this runs each time the page lists the threads
    for t in threads:
        if t.get("branch") and not t.get("archived"):
            if not t.get("parent"):
                head = head or _head(wid)
            by_into.setdefault(_target(wid, t, head)[0], []).append(t)
    root, out = Path(workspace(wid)["path"]), set()
    for into, ts in by_into.items():
        waiting = set(_asked(root, "branch", "--format=%(refname:short)", "--no-merged", into, "--list", "swim/*").split())
        out |= {t["id"] for t in ts if t["branch"] in waiting}
    return out


class MergeConflict(ValueError):
    """A merge git could not do alone. `into` is the branch it was merging into."""

    def __init__(self, message: str, into: str):
        super().__init__(message)
        self.into = into


_MERGING: dict[tuple[str, str], threading.Lock] = {}  # (the repo, the branch merged into) -> its turn


def _turn(where: Path, into: str) -> threading.Lock:
    """One merge at a time into a branch: two sub-threads that end together take turns, never git's index at once.
    Merges into different branches still run side by side."""
    with lock:
        return _MERGING.setdefault((str(where), into), threading.Lock())


def merge(wid: str, tid: str) -> dict:
    """Merge the thread's branch into its parent's branch, or into the folder's current branch. A merge into the same
    branch already on its way is waited for (`_turn`)."""
    t = get_thread(wid, tid)
    if not t.get("branch"):
        raise ValueError("this thread has no branch")
    into, parent = _target(wid, t)
    where = thread_dir(wid, parent) if parent else Path(workspace(wid)["path"])
    with _turn(where, into):
        commit_work(wid, t, f"{agent_name(wid)}: {t['title']}")
        if parent:
            commit_work(wid, parent, f"{agent_name(wid)}: {parent['title']}")
        r = _hgit(where, *_ident(where), "merge", "--no-ff", "--no-verify", "-m", f"Merge thread: {t['title']}", t["branch"])
        if r.returncode != 0:
            why = " ".join((r.stderr.strip() or r.stdout.strip()).split())[:300]
            if "index.lock" in why:  # git busy there (an agent's own commit): no merge was started, so none is aborted
                raise ValueError(f"Git is busy in {into} right now; nothing was changed. Merge again in a moment.")
            _hgit(where, "merge", "--abort")
            raise MergeConflict(f"Could not merge into {into}: {why} Nothing was changed.", into)
    return update_thread(wid, tid, merged=now(), merge_held=None)


def held_merges(wid: str, tid: str) -> list[dict]:
    """The sub-threads whose merge into this thread waits for its turn to end (the merge route's `merge_held`)."""
    held = [t for t in list_threads(wid) if t.get("parent") == tid and t.get("merge_held") and not t.get("archived")]
    return sorted(held, key=lambda t: t["merge_held"])  # in the order they asked


# --------------------------------------------------- knowledge and principles

def _kb_name(name: str) -> str:
    """A path in the knowledge folder, any kind of file: `pricing.md`, `research/rivals/acme.pdf`."""
    name = name.strip().strip("/")
    parts = name.split("/")
    if not all(re.fullmatch(r"[\w][\w .()-]*", p) for p in parts) or any(p.strip(".") == "" for p in parts):
        raise ValueError("bad file name")
    return name


def _md_name(name: str) -> str:
    """A text file in the knowledge folder; `.md` is added when it has no text kind (TEXT_KINDS)."""
    name = name.strip().strip("/")
    return _kb_name(name if Path(name).suffix.lower() in TEXT_KINDS else name + ".md")


TEXT_KINDS = {".md", ".txt", ".csv", ".json"}


def _summary(p: Path) -> str:
    if p.suffix.lower() not in TEXT_KINDS:
        return ""
    with p.open(encoding="utf-8", errors="replace") as f:
        head = f.read(4000)
    return next((l.strip("# ").strip() for l in head.splitlines() if l.strip()), "")[:120]


def list_knowledge(wid: str) -> list[dict]:
    """Every file in the knowledge folder, in its folders: markdown notes, and documents dropped there."""
    kb = state_dir(wid) / "knowledge"
    out = []
    for p in sorted(kb.rglob("*")):
        rel = p.relative_to(kb)
        if p.is_file() and not any(part.startswith(".") for part in rel.parts):
            out.append({"name": rel.as_posix(), "summary": _summary(p), "size": p.stat().st_size})
    return out


def knowledge_path(wid: str, name: str) -> Path:
    """The file itself, for documents that are not text. FileNotFoundError if there is none."""
    p = state_dir(wid) / "knowledge" / _kb_name(name)
    if not p.is_file():
        raise FileNotFoundError(name)
    return p


def read_knowledge(wid: str, name: str) -> str:
    return (state_dir(wid) / "knowledge" / _md_name(name)).read_text(encoding="utf-8")


def _versioned(wid: str, what: str, path: str, thread: str = "") -> None:
    """One change to the knowledge base or the principles, committed alone, with the thread it was made from."""
    commit(wid, what + (f"\n\nThread: {thread}" if thread else ""), (path,))


def write_knowledge(wid: str, name: str, text: str, thread: str = "") -> str:
    name = _md_name(name)
    p = state_dir(wid) / "knowledge" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    _versioned(wid, f"Knowledge: {name}", f"knowledge/{name}", thread)
    return name


def add_knowledge_file(wid: str, folder: str, name: str, data: bytes) -> str:
    """A file dropped into the knowledge base, kept as it is. A name already taken gets a number."""
    if not data:
        raise ValueError("empty file")
    if len(data) > UPLOAD_MAX:
        raise ValueError(f"a file is at most {UPLOAD_MAX // (1024 * 1024)} MB")
    base = re.sub(r"[^\w .()-]", "-", Path(name or "").name).strip(" .-") or "file"
    if not re.match(r"\w", base):
        base = "file-" + base
    folder = _kb_name(folder) if folder.strip("/ ") else ""
    stem, ext = Path(base).stem, Path(base).suffix
    with lock:
        kb = state_dir(wid) / "knowledge"
        n = 1
        while True:
            rel = _kb_name("/".join(x for x in (folder, base if n == 1 else f"{stem} {n}{ext}") if x))
            if not (kb / rel).exists():
                break
            n += 1
        (kb / rel).parent.mkdir(parents=True, exist_ok=True)
        (kb / rel).write_bytes(data)
    _versioned(wid, f"Knowledge: add {rel}", f"knowledge/{rel}")
    return rel


def delete_knowledge(wid: str, name: str, thread: str = "") -> None:
    kb = state_dir(wid) / "knowledge"
    name = _kb_name(name)
    p = kb / (name if Path(name).suffix else name + ".md")
    p.unlink(missing_ok=True)
    for d in p.parents:  # drop folders the delete left empty
        if d == kb or any(d.iterdir()):
            break
        d.rmdir()
    _versioned(wid, f"Knowledge: remove {name}", str(p.relative_to(kb.parent)), thread)


# Folders skipped when a workspace folder is not a git repo (a repo's own .gitignore decides there).
_SKIP = {"node_modules", "__pycache__", "venv", "env", "dist", "build", "target", "vendor"}
_MAX_DOCS = 2000


def list_docs(wid: str) -> list[dict]:
    """Every .md file in the workspace folder, outside `.swim/`. Only the owner writes them (write_doc)."""
    root = Path(workspace(wid)["path"])
    paths: list[str] | None = None
    if (root / ".git").exists():
        r = _hgit(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md")
        if r.returncode == 0:
            paths = sorted({p for p in r.stdout.split("\0") if p})
    if paths is None:
        paths = []
        for d, dirs, files in os.walk(root):
            dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x not in _SKIP)
            rel = Path(d).relative_to(root)
            paths += [(rel / f).as_posix() for f in sorted(files) if f.endswith(".md")]
            if len(paths) >= _MAX_DOCS:
                break
    out = []
    for rel in paths:
        p = root / rel
        if rel.split("/")[0] == ".swim" or not p.is_file():
            continue
        out.append({"path": rel, "summary": _summary(p)})
        if len(out) >= _MAX_DOCS:
            break
    return out


def _doc(wid: str, path: str) -> Path:
    root = Path(workspace(wid)["path"]).resolve()
    p = (root / path).resolve()
    if p.suffix != ".md" or not p.is_relative_to(root) or p.relative_to(root).parts[:1] == (".swim",):
        raise ValueError("not a markdown file in this workspace")
    return p


def read_doc(wid: str, path: str) -> str:
    return _doc(wid, path).read_text(encoding="utf-8", errors="replace")


def write_doc(wid: str, path: str, text: str) -> None:
    """The owner saving a file from Knowledge: the one write into the folder itself, and only
    to a .md file that is already there. Not committed: the folder's git is the owner's."""
    p = _doc(wid, path)
    if not p.is_file():
        raise FileNotFoundError(path)
    p.write_text(text, encoding="utf-8")


def read_doctrine(wid: str) -> str:
    p = state_dir(wid) / "doctrine.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def write_doctrine(wid: str, text: str, thread: str = "") -> None:
    (state_dir(wid) / "doctrine.md").write_text(text, encoding="utf-8")
    _versioned(wid, "Principles updated", "doctrine.md", thread)
