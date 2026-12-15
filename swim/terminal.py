"""Terminals: commands the owner starts from Swim and leaves running (dev servers, watchers),
and shells the owner types in.

A terminal is one shell command, or an interactive shell, run from the root of a place:

- a thread's worktree, when it is started from a thread that has its own branch;
- the workspace folder otherwise, or always for a shortcut marked `folder`
  (Docker, databases: things that own fixed ports and names and can exist only once).

Each one runs on a pseudo-terminal held by its own small detached process (`ptyhost.py`),
which writes the output to a log file and takes what the owner types from a named pipe.
So a Swim restart does not stop a terminal. Runtime state is not committed:

    .swim/runs/terminals/<id>.json   command, place, pid, exit code
    .swim/runs/terminals/<id>.log    its output, as the terminal received it
    .swim/runs/terminals/<id>.in     the pipe for input and resizing

Shortcuts are commands saved on the workspace (`shortcuts` in workspace.json).
Swim also suggests the dev commands it finds in the folder.

A shortcut with several steps is a launch: one button that starts a whole project. Its steps
start in order, each in its own terminal. Main sets them with a `launch` block in a reply.
"""
from __future__ import annotations

import base64
import errno
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import confine, deps, permissions, legacy, store

TAIL = 64_000  # bytes of output sent to the web app
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
DEV_SCRIPTS = ("dev", "start", "serve", "watch")
COMPOSE = ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")
ONCE = re.compile(r"^\s*(sudo\s+)?(docker|docker-compose|podman)\b")
HOST = Path(__file__).with_name("ptyhost.py")
DOCKER = re.compile(r"\b(docker|docker-compose|podman)\b")
LAUNCH_RE = re.compile(r"```launch[ \t]*\n(.*?)```", re.S)
FLAGS_RE = re.compile(r"^((?:wait|folder)(?:[ ,]+(?:wait|folder))*):\s+(.+)$", re.I)

_procs: dict[str, subprocess.Popen] = {}
_going: dict[tuple, str] = {}  # launches on their way: (workspace, shortcut, thread) -> the terminal of the step they are at


def _dir(wid: str) -> Path:
    return store.state_dir(wid) / "runs" / "terminals"


def _path(wid: str, term_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-z-]+", term_id):
        raise KeyError(term_id)
    return _dir(wid) / f"{term_id}.json"


def folder_only(command: str) -> bool:
    """Commands that should exist once per workspace, not once per thread."""
    return bool(ONCE.match(command))


def _alive(term: dict) -> bool:
    proc = _procs.get(term["id"])
    if proc is not None:
        return proc.poll() is None
    try:  # after a restart (exec) the process is still our child: reap it if it ended
        done, _ = os.waitpid(term["pid"], os.WNOHANG)
        return done == 0
    except ChildProcessError:
        pass
    try:
        os.killpg(term["pid"], 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _refresh(wid: str, term: dict) -> dict:
    """Notice that a terminal has ended, and record how."""
    if term.get("ended") or _alive(term):
        return term
    with store.lock:
        code_file = _path(wid, term["id"]).with_suffix(".code")
        code = code_file.read_text().strip() if code_file.exists() else ""
        term["ended"] = store.now()
        term["code"] = int(code) if code.lstrip("-").isdigit() else None
        store.write_json(_path(wid, term["id"]), term)
        code_file.unlink(missing_ok=True)
        _procs.pop(term["id"], None)
    return term


def view(term: dict) -> dict:
    return {**term, "running": not term.get("ended")}


def get(wid: str, term_id: str) -> dict:
    term = store.read_json(_path(wid, term_id))
    if term is None:
        raise KeyError(term_id)
    return view(_refresh(wid, term))


def listing(wid: str) -> list[dict]:
    out = []
    for p in sorted(_dir(wid).glob("*.json")):
        term = store.read_json(p)
        if term:
            out.append(view(_refresh(wid, term)))
    return out


def place(wid: str, tid: str | None = None, folder: bool = False) -> tuple[Path, dict | None]:
    """Where something started from a thread runs: its worktree if it has one, or the workspace folder."""
    ws = store.workspace(wid)
    if tid and not folder:
        t = store.get_thread(wid, tid)
        if t.get("branch"):
            wt = store.thread_dir(wid, t)
            deps.bring(Path(ws["path"]), wt)  # a worktree made before this existed gets them at its next start
            return wt, t
    return Path(ws["path"]), None



def _env() -> dict:
    """A terminal's environment: Swim's own, less its Python environment, which belongs to Swim
    and not to the projects the terminals run in (`uv run` there would warn and ignore it)."""
    env = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "FORCE_COLOR", "VIRTUAL_ENV")}
    venv = os.environ.get("VIRTUAL_ENV")
    if venv:
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if p != os.path.join(venv, "bin"))
    env.update(TERM="xterm-256color", COLORTERM="truecolor", PYTHONUNBUFFERED="1")
    return env

def start(wid: str, command: str = "", tid: str | None = None, name: str | None = None, folder: bool = False,
          shell: bool = False, launch: str | None = None) -> dict:
    """Run `command` from the root of the thread's worktree, or of the workspace folder.

    A command already running in the same place is returned, not started twice.
    With `shell`, start the owner's interactive shell instead: as many as they like.
    `launch` is the name of the shortcut it is a step of, if any.
    """
    command = command.strip()
    if shell:
        program = os.environ.get("SHELL") or "/bin/sh"
        command, argv = Path(program).name, [program, "-l"]
    elif not command:
        raise ValueError("empty command")
    else:
        argv = ["/bin/sh", "-c", command]
    cwd, thread = place(wid, tid, folder or (not shell and folder_only(command)))
    with store.lock:
        for term in listing(wid):
            if not shell and term["running"] and term["command"] == command and term["cwd"] == str(cwd) \
                    and not term.get("shell"):
                return term
        term_id = datetime.now().strftime("%H%M%S-") + secrets.token_hex(2)
        path = _path(wid, term_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        # a step run in a thread's copy can reach what git does not track there (.env) in the folder itself
        env = legacy.old_env({**_env(), "SWIM_FOLDER": store.workspace(wid)["path"]})  # buttons saved with the old names
        path.with_suffix(".log").touch()
        os.mkfifo(path.with_suffix(".in"), 0o600)
        proc = subprocess.Popen(confine.wrap([sys.executable, str(HOST), str(path.with_suffix("")), *argv], f"{wid} {term_id}"), cwd=cwd,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True, env=env)
        _procs[term_id] = proc
        term = {"id": term_id, "workspace": wid, "command": command, "name": (name or "").strip() or command,
                "shell": shell, "launch": launch,
                "thread": thread["id"] if thread else None, "thread_title": thread["title"] if thread else None,
                "cwd": str(cwd), "pid": proc.pid, "started": store.now(), "ended": None, "code": None}
        store.write_json(path, term)
    return view(term)


def stop(wid: str, term_id: str) -> dict:
    """Ask the terminal's whole process group to end."""
    term = get(wid, term_id)
    if term["running"]:
        try:
            os.killpg(term["pid"], signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
        with store.lock:
            store.write_json(_path(wid, term_id), {**{k: v for k, v in term.items() if k != "running"}, "stopped": True})
    return get(wid, term_id)


def remove(wid: str, term_id: str) -> None:
    """Forget a terminal that has ended, with its output."""
    if get(wid, term_id)["running"]:
        raise ValueError("Stop the terminal first.")
    for suffix in (".json", ".log", ".code", ".in"):
        _path(wid, term_id).with_suffix(suffix).unlink(missing_ok=True)


def output(wid: str, term_id: str, lines: int | None = None) -> str:
    """The end of the terminal's output, as plain text: its last `lines` lines when given."""
    get(wid, term_id)
    try:
        with open(_path(wid, term_id).with_suffix(".log"), "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - TAIL))
            raw = f.read()
    except FileNotFoundError:
        return ""
    text = ANSI.sub("", raw.decode("utf-8", "replace")).replace("\r\n", "\n")
    kept = [line.rsplit("\r", 1)[-1] for line in text.split("\n")]  # keep the last redraw of a line
    return "\n".join(kept[-lines - 1:] if lines and lines > 0 else kept)


def read(wid: str, term_id: str, at: int = -1) -> tuple[bytes, int]:
    """The raw output from byte `at` on, and where it now ends. A negative `at` starts near the end."""
    try:
        with open(_path(wid, term_id).with_suffix(".log"), "rb") as f:
            size = f.seek(0, os.SEEK_END)
            start = max(0, size - TAIL) if at < 0 or at > size else at
            f.seek(start)
            return f.read(), size
    except FileNotFoundError:
        return b"", 0


def send(wid: str, term_id: str, data: str = "", cols: int | None = None, rows: int | None = None) -> None:
    """Type `data` into a running terminal, and tell it its size on screen."""
    if not get(wid, term_id)["running"]:
        raise ValueError("This terminal has ended.")
    pipe = _path(wid, term_id).with_suffix(".in")
    if not pipe.exists():
        raise ValueError("This terminal was started before terminals took input. Run it again.")
    lines = []
    if cols and rows:
        lines.append({"r": [min(cols, 1000), min(rows, 1000)]})
    raw = data.encode()
    lines += [{"d": base64.b64encode(raw[i:i + 3000]).decode()} for i in range(0, len(raw), 3000)]
    with store.lock:  # one writer at a time keeps the lines whole
        for _ in range(40):  # its host opens the pipe a moment after it starts
            try:
                fd = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
                break
            except OSError as err:
                if err.errno != errno.ENXIO:
                    raise ValueError("This terminal has ended.") from err
                time.sleep(0.05)
        else:
            raise ValueError("This terminal is not answering.")
        try:
            os.set_blocking(fd, True)
            for line in lines:
                os.write(fd, json.dumps(line).encode() + b"\n")
        finally:
            os.close(fd)


# -------------------------------------------------------------- agents

TYPE_RISK = "It types in your terminal: what it runs there runs as you, wherever that shell is (ssh, sudo)."
SETTLE = 1.5  # seconds an agent's keys get to show their first output before the answer


def agent_types(wid: str, tid: str, term_id: str, data: str) -> dict:
    """An agent types in a running terminal. Each time is put to the owner first, whatever the preferences:
    the terminal is theirs and may be a shell on another machine. Answers its output a moment after."""
    term = get(wid, term_id)
    if not term["running"]:
        raise ValueError("This terminal has ended.")
    shown = data if len(data) < 500 else data[:500] + "…"
    from . import gate  # what is typed is held to the floor of the agents' own commands
    why = permissions.owner_says(wid, tid, "Terminal", f"Type in {term['name']} ({term_id}):\n{shown}", TYPE_RISK,
                                 critical=bool(gate.critical("Bash", {"command": data})))
    if why:
        return {"error": why, "refused": True}
    send(wid, term_id, data)
    time.sleep(SETTLE)
    return {"ok": True, "output": output(wid, term_id, 40)}


def prompt(wid: str, tid: str = "") -> str:
    """What an agent is told of the terminals: the ones running, one line each. Never their output: it reads that
    itself when it needs it."""
    running = [x for x in listing(wid) if x["running"]]
    running.sort(key=lambda x: (x.get("thread") != tid, not x.get("shell")))
    def line(x: dict) -> str:
        where = "this thread" if tid and x.get("thread") == tid else (f"thread \"{x['thread_title']}\"" if x.get("thread_title") else "the folder")
        kind = "shell" if x.get("shell") else f"command `{x['command'].splitlines()[0][:80]}`"
        return f"- `{x['id']}`: {x['name']}, {kind}, from {where}, started {x['started'][:16].replace('T', ' ')}"
    shown = "\n".join(line(x) for x in running[:15]) or "(none)"
    return f"""
## Terminals
The owner's terminals in this workspace (the shells they open in the dock, the commands the buttons run), running now:
{shown}
When the owner talks about their terminal or shell ("look at my shell", "it crashed"), read it rather than ask them to paste it. When it is not clear which one, the one of this thread.
- Read the end of one: `curl -s -H "X-Swim-Agent: $SWIM_AGENT" "$SWIM_URL/api/ws/{wid}/terminals/<id>?lines=80"` (`output`, as text). All of them, running or ended: `GET …/api/ws/{wid}/terminals`.
- Type in one: `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json' "$SWIM_URL/api/ws/{wid}/terminals/<id>/input" -d '{{"data": "sudo apt-get update\\n"}}'`. Keys as they are typed: end with `\\n` to run it, `\\u0003` is Ctrl+C. Each time waits for the owner's answer in this thread, whatever the preferences; your call holds until then and gives the output a moment after. Refused, do not get it done another way.
- It is the owner's terminal, maybe a shell on another machine: type one command at a time, read what it gave before the next, and never type a password (the owner types it).
"""


# -------------------------------------------------------------- shortcuts

def shortcuts(ws: dict) -> list[dict]:
    """The workspace's saved shortcuts, then the dev commands found in its folder.

    The guesses stop once Main has set the buttons: they would repeat what its launch starts.
    """
    out = [{**s, "saved": True} for s in ws.get("shortcuts") or []]
    if any(s.get("by") for s in out):
        return out
    known = {s["command"] for s in out}
    for s in suggested(Path(ws["path"])):
        if s["command"] not in known:
            out.append({**s, "saved": False})
    return out


def suggested(root: Path) -> list[dict]:
    """Dev commands of the project: package.json scripts, Grunt tasks, Docker Compose."""
    out = []
    try:
        scripts = json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts") or {}
    except (OSError, ValueError, AttributeError):
        scripts = {}
    pm = next((pm for lock, pm in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lockb", "bun"),
                                   ("bun.lock", "bun")) if (root / lock).exists()), "npm")
    for script in DEV_SCRIPTS:
        if script in scripts:
            out.append({"name": script, "command": f"{pm} run {script}", "folder": False})
    for gruntfile in ("Gruntfile.js", "Gruntfile.cjs", "Gruntfile.coffee"):
        try:
            tasks = set(re.findall(r"registerTask\(\s*['\"]([\w:-]+)['\"]", (root / gruntfile).read_text(encoding="utf-8")))
        except OSError:
            continue
        for task in DEV_SCRIPTS:
            if task in tasks and not any(s["name"] == task for s in out):
                out.append({"name": f"grunt {task}", "command": f"npx grunt {task}", "folder": False})
    if any((root / name).exists() for name in COMPOSE):
        out.append({"name": "docker", "command": "docker compose up", "folder": True})
    return out


def save_shortcut(wid: str, command: str, name: str | None = None, folder: bool | None = None) -> list[dict]:
    command = command.strip()
    if not command:
        raise ValueError("empty command")
    ws = store.workspace(wid)
    rest = [s for s in ws.get("shortcuts") or [] if s["command"] != command]
    new = {"name": (name or "").strip() or command, "command": command,
           "folder": folder_only(command) if folder is None else bool(folder)}
    return shortcuts(store.update_workspace(wid, {"shortcuts": [*rest, new]}))


def remove_shortcut(wid: str, command: str) -> list[dict]:
    ws = store.workspace(wid)
    rest = [s for s in ws.get("shortcuts") or [] if s["command"] != command]
    return shortcuts(store.update_workspace(wid, {"shortcuts": rest}))


# ---------------------------------------------------------------- launches
# A launch is a shortcut with several steps. In a `launch` block, as Main writes it:
#
#     Start
#     - wait: docker compose up -d --wait
#     - wait: pnpm install
#     - pnpm dev
#
# A line is a button's name, and the `- ` lines under it are its steps. `wait:` marks a step that
# has to end well before the next one starts. A step without it is left running, and the next
# one starts at once. `folder:` marks a step that always runs in the workspace folder.

def parse_launch(text: str) -> tuple[str, list[dict] | None]:
    """Split an agent reply into (text without launch blocks, the buttons those blocks set)."""
    blocks = LAUNCH_RE.findall(text)
    if not blocks:
        return text.strip(), None
    buttons: list[dict] = []
    for line in "\n".join(blocks).splitlines():
        line = line.strip()
        if not re.match(r"[-*](\s|$)", line):
            if line.strip("#*: "):
                buttons.append({"name": line.strip("#*: ")[:40], "steps": []})
            continue
        m = FLAGS_RE.match(line[1:].strip())
        flags, command = (m.group(1).lower(), m.group(2).strip()) if m else ("", line[1:].strip())
        if len(command) > 1 and command[0] == command[-1] == "`":
            command = command[1:-1].strip()
        if not command:
            continue
        if not buttons:
            buttons.append({"name": "Start", "steps": []})
        # a step that talks to Docker anywhere in it (`until docker compose exec ...`) is the folder's too
        buttons[-1]["steps"].append({"command": command, "wait": "wait" in flags,
                                     "folder": "folder" in flags or bool(DOCKER.search(command))})
    return LAUNCH_RE.sub("", text).strip(), buttons


def set_buttons(wid: str, buttons: list[dict], by: str = "") -> list[dict]:
    """Add or replace shortcuts by name, as `parse_launch` returns them. One with no steps is removed."""
    with store.lock:
        saved = list(store.workspace(wid).get("shortcuts") or [])
        for b in buttons:
            command = "\n".join(s["command"] for s in b["steps"])
            saved = [s for s in saved if s["name"].casefold() != b["name"].casefold() and s["command"] != command]
            if not command:
                continue
            new = {"name": b["name"], "command": command, "folder": all(s["folder"] for s in b["steps"])}
            if len(b["steps"]) > 1:
                new["steps"] = b["steps"]
            if by:
                new["by"] = by
            saved.append(new)
        return shortcuts(store.update_workspace(wid, {"shortcuts": saved}))


def launch(wid: str, command: str, tid: str | None = None) -> dict:
    """Start a saved shortcut: its steps in order, each in its own terminal. Returns the first one.

    A step marked `wait` has to end well before the next one starts, and its terminal is then
    forgotten. A step that fails, or that the owner stops, ends the launch there with its output kept.
    The other steps are left running. A launch is followed by a thread of this server: a restart
    in the middle leaves what was started running, and what was left is not started.
    """
    cut = next((s for s in store.workspace(wid).get("shortcuts") or [] if s["command"] == command), None)
    if cut is None:
        raise KeyError(command)
    steps = cut.get("steps") or [{"command": cut["command"], "wait": False, "folder": bool(cut.get("folder"))}]
    key = (wid, command, tid)
    with store.lock:
        if key in _going:  # clicked twice: it is already on its way
            return get(wid, _going[key])
        term = start(wid, steps[0]["command"], tid, None if len(steps) > 1 else cut["name"], steps[0]["folder"],
                     launch=cut["name"])
        if len(steps) > 1:
            _going[key] = term["id"]
            threading.Thread(target=_follow, args=(key, cut["name"], steps, term), daemon=True).start()
    return term


def _follow(key: tuple, name: str, steps: list[dict], term: dict) -> None:
    wid, _, tid = key
    try:
        for step, nxt in zip(steps, steps[1:]):
            if step["wait"]:
                while get(wid, term["id"])["running"]:
                    time.sleep(0.2)
                term = get(wid, term["id"])
                if term["code"] != 0 or term.get("stopped"):
                    return
            with store.lock:  # the launch always points at a terminal that exists
                if step["wait"]:
                    remove(wid, term["id"])
                term = start(wid, nxt["command"], tid, folder=nxt["folder"], launch=name)
                _going[key] = term["id"]
    except Exception:
        pass  # a terminal, the thread or the workspace is gone: there is nothing left to follow
    finally:
        _going.pop(key, None)
