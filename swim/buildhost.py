"""The build machine: another computer of the owner's where a workspace's agents build and run what this one cannot
(a macOS app, with Swim on a Linux server). Per workspace, off until the owner sets it in Preferences (`buildhost` in
workspace.json: `host`, `user`, `allow`).

`run` copies the thread's folder there (rsync, less what git ignores, to `swim-builds/<workspace>/<thread>/`: the
machine keeps its build caches between runs), runs one command in it over SSH and gives back its output. A command
that starts with one of the owner's `allow` lines runs at once; any other is put to the owner in the thread first,
each time (`permissions.owner_says`).

Swim has a key of its own for this (`$SWIM_HOME/buildhost_ed25519`), and the machine lets that key do one thing: call
the gate (`GATE`, installed there by the owner with `install`), which takes a copy into `swim-builds/` or a command
run from a thread's folder there, logs each, and refuses the rest. An agent never gets a shell: gate.py puts any
command of its own that names the key to the owner. Standard library only; needs `ssh` and `rsync` on both sides.

What a build leaves there is given back (`sweep`, each night from tidy.py, and `drop` when a thread is archived): the
gate lists a workspace's folders with their size (`swim-list`) and removes one (`swim-drop`), with the Xcode
DerivedData made from it. A folder goes once its thread is archived or gone, or has not built for `IDLE_DAYS` (a new
build copies it again). The last build of each thread is kept in the workspace's `runs/buildhost.json`. A gate from
before (`GATE_VERSION` missing from its ping) refuses both: the owner pastes the install line again.
"""
from __future__ import annotations

import base64
import os
import re
import shlex
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from . import permissions, store

KEY = "buildhost_ed25519"
GATE_VERSION = "gate 2"  # said by the gate's ping: what it knows (2: swim-list and swim-drop, the clean-up)
IDLE_DAYS = 14  # days a thread's folder stays there with no build
ROOT = "swim-builds"
MOST = 20_000  # characters of output given back: its end, where a build says what failed
# How an approval names it: a tool name, one word (permissions._name takes no space).
TOOL = "BuildMachine"
RISK = "It runs on your other computer, and is not one of the commands you allowed there."
DEFAULT_ALLOW = ["cargo build", "cargo check", "cargo test", "cargo clippy", "swift build", "swift test", "xcodebuild", "open "]
SSH = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=accept-new", "-o", "IdentitiesOnly=yes"]

# What the key may do on the machine. POSIX sh: it runs on macOS and Linux alike.
GATE = r"""#!/bin/sh
# Swim's gate (swim/buildhost.py): the one thing Swim's key may run on this computer.
ROOT="$HOME/swim-builds"
cmd="$SSH_ORIGINAL_COMMAND"
mkdir -p "$ROOT" "$HOME/.swim-build"
echo "$(date '+%F %T') $cmd" >> "$HOME/.swim-build/log"
no() { echo "Swim's gate refused: $1" >&2; exit 1; }
set -f
case "$cmd" in
  swim-ping) echo "ok $(uname -s) $(uname -m) gate 2"; exit 0 ;;
  "rsync --server "*)
    case "$cmd" in *..*|*\;*|*\&*|*\|*|*\`*|*\$*|*\<*|*\>*) no "not a plain copy" ;; esac
    dest="${cmd##* }"
    case "$dest" in swim-builds/?*) ;; *) no "a copy goes into swim-builds/ only" ;; esac
    mkdir -p "$HOME/$dest"; cd "$HOME" || exit 1
    exec $cmd ;;
  "swim-run "*)
    set -- $cmd
    case "$2" in ""|/*|*..*|*[!A-Za-z0-9._/-]*) no "not a thread's folder" ;; esac
    cd "$ROOT/$2" 2>/dev/null || no "no such folder: copy first"
    line=$(printf %s "$3" | base64 -d 2>/dev/null || printf %s "$3" | base64 -D) || no "unreadable command"
    exec "${SHELL:-/bin/sh}" -lc "$line" ;;
  "swim-list "*)
    set -- $cmd
    case "$2" in ""|.*|*[!A-Za-z0-9._-]*) no "not a workspace" ;; esac
    log="$HOME/.swim-build/log"; tail -n 2000 "$log" > "$log.$$" && mv "$log.$$" "$log"
    cd "$ROOT/$2" 2>/dev/null || exit 0
    set +f
    for d in */; do [ -d "$d" ] && echo "${d%/} $(du -sk "$d" | cut -f1)"; done
    exit 0 ;;
  "swim-drop "*)
    set -- $cmd
    case "$2" in [A-Za-z0-9_]*/[A-Za-z0-9_]*) ;; *) no "not a thread's folder" ;; esac
    case "$2" in */*/*|*..*|*[!A-Za-z0-9._/-]*) no "not a thread's folder" ;; esac
    dir="$ROOT/$2"
    [ -d "$dir" ] || { echo "dropped 0"; exit 0; }
    kb=$(du -sk "$dir" | cut -f1)
    set +f
    # What Xcode keeps of a build elsewhere: a DerivedData folder per project path, so one per thread.
    for p in "$HOME/Library/Developer/Xcode/DerivedData"/*/info.plist; do
      [ -f "$p" ] || continue
      if grep -qF "$dir/" "$p" 2>/dev/null || { command -v plutil >/dev/null && plutil -extract WorkspacePath raw -o - "$p" 2>/dev/null | grep -qF "$dir/"; }; then
        kb=$((kb + $(du -sk "${p%/info.plist}" | cut -f1))); rm -rf "${p%/info.plist}"
      fi
    done
    rm -rf "$dir"
    echo "dropped $kb" ;;
  *) no "only Swim's copies, runs and clean-ups" ;;
esac
"""


class Unset(RuntimeError):
    """The workspace has no build machine, or it cannot be reached."""


def _home() -> Path:
    return Path(os.environ.get("SWIM_HOME", "~/.swim")).expanduser()


def key(make: bool = True) -> Path:
    """Swim's own key for build machines, made the first time it is needed."""
    path = _home() / KEY
    if make and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "swim-build", "-f", str(path)], check=True,
                       capture_output=True)
    return path


def config(ws: dict) -> dict:
    got = ws.get("buildhost") or {}
    return {"host": got.get("host", ""), "user": got.get("user", ""), "allow": list(got.get("allow") or [])}


def clean(body: dict) -> dict:
    """What the owner typed, checked: a host and a user that are plain names, and the commands allowed, one a line."""
    host, user = str(body.get("host") or "").strip(), str(body.get("user") or "").strip()
    if host and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
        raise ValueError("a host is a name or an address, such as my-mac or 100.64.0.2")
    if user and not re.fullmatch(r"[A-Za-z0-9._-]+", user):
        raise ValueError("a user is the short name of the account on that machine")
    allow = body.get("allow")
    allow = allow.splitlines() if isinstance(allow, str) else list(allow or [])
    return {"host": host, "user": user, "allow": [a.strip() for a in allow if a.strip()][:40]}


def install() -> str:
    """What the owner pastes once in a terminal of the build machine: the gate, and the key allowed to call it only.
    One pipe into `sh`, so it reads the same in any shell the owner uses there (zsh, bash, fish)."""
    public = key().with_suffix(".pub").read_text().strip()
    script = f"""set -e
mkdir -p "$HOME/.swim-build" "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
cat > "$HOME/.swim-build/gate.sh" <<'SWIM_GATE_END'
{GATE}SWIM_GATE_END
chmod 700 "$HOME/.swim-build/gate.sh"
keys="$HOME/.ssh/authorized_keys"
touch "$keys"
grep -v ' swim-build$' "$keys" > "$keys.swim" || true
echo "command=\\"$HOME/.swim-build/gate.sh\\",restrict {public}" >> "$keys.swim"
mv "$keys.swim" "$keys"
chmod 600 "$keys"
echo 'Swim may now build here.'
"""
    return f"echo {base64.b64encode(script.encode()).decode()} | base64 --decode | sh"


def _target(cfg: dict) -> str:
    if not cfg["host"] or not cfg["user"]:
        raise Unset("This workspace has no build machine: the owner sets one in its Preferences, under Access.")
    return f"{cfg['user']}@{cfg['host']}"


def _ssh(cfg: dict, remote: str, timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", "-i", str(key()), *SSH, _target(cfg), remote], capture_output=True, text=True,
                          timeout=timeout, errors="replace")


def check(ws: dict) -> dict:
    """Whether the machine answers Swim's gate: {ok, says}."""
    cfg = config(ws)
    try:
        r = _ssh(cfg, "swim-ping", 20)
    except Unset as why:
        return {"ok": False, "says": str(why)}
    except (subprocess.TimeoutExpired, OSError) as why:
        return {"ok": False, "says": f"No answer from {cfg['host']}: {why}"}
    if r.returncode == 0 and r.stdout.startswith("ok"):
        said = r.stdout.strip()[3:]
        if GATE_VERSION not in said:
            return {"ok": True, "old": True, "says": said + ". Its gate is from before the clean-up: paste the line of"
                    " \"Set up that computer\" there again, so Swim can remove the builds it no longer needs"}
        return {"ok": True, "says": said.replace(" " + GATE_VERSION, "")}
    said = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["no answer"]
    return {"ok": False, "says": said[0][:300]}


def allowed(cfg: dict, command: str) -> bool:
    """A command the owner allowed: it starts with one of their lines, and is one command (nothing chained to it)."""
    if re.search(r"[;&|`\n]|\$\(|>|<", command):
        return False
    return any(command == a.strip() or command.startswith(a if a.endswith(" ") else a + " ") for a in cfg["allow"])


def _place(wid: str, tid: str) -> str:
    return f"{re.sub(r'[^A-Za-z0-9._-]', '_', wid)}/{re.sub(r'[^A-Za-z0-9._-]', '_', tid)}"


def excludes(src: Path) -> list[str]:
    """What git ignores in `src`, as rsync's own rules: its .gitignore files read here and passed one by one. The
    Mac's rsync (openrsync) does not read a .gitignore itself, and what is ignored must be kept there: build caches
    are made on that machine only. Git lets the last rule that matches win, rsync the first: so they go reversed."""
    try:
        r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "--", ".gitignore", "*/.gitignore"], cwd=src,
                           capture_output=True, text=True, timeout=30)
        files = [f for f in r.stdout.splitlines() if f] if r.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):
        files = []
    if not files and (src / ".gitignore").is_file():
        files = [".gitignore"]
    rules: list[str] = []
    for name in sorted(files, key=lambda f: f.count("/")):
        base = "/" + name[:-len(".gitignore")]  # "/" at the root, "/app/" below
        try:
            lines = (src / name).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            keep = line.startswith("!")
            pat = line[1:] if keep else line
            flag = "--include=" if keep else "--exclude="
            if "/" in pat.rstrip("/"):  # a slash inside: from that .gitignore's folder
                rules.append(flag + base + pat.lstrip("/"))
            elif base == "/":  # a bare name: anywhere
                rules.append(flag + pat)
            else:
                rules += [flag + base + pat, flag + base + "**/" + pat]
    return rules[::-1]


def copy(cfg: dict, src: Path, place: str) -> None:
    """The thread's folder as it stands, to the machine: what git ignores stays here, and stays there (its caches)."""
    r = subprocess.run(["rsync", "-az", "--delete", "--exclude=.git", "--exclude=.swim", *excludes(src),
                        "-e", shlex.join(["ssh", "-i", str(key()), *SSH]), f"{src}/", f"{_target(cfg)}:{ROOT}/{place}/"],
                       capture_output=True, text=True, timeout=900, errors="replace")
    if r.returncode != 0:
        raise Unset("The copy to the build machine failed: " + ((r.stderr or r.stdout).strip()[-400:] or "no reason given"))


def run(wid: str, tid: str, command: str, timeout: float = 1800) -> dict:
    timeout = min(max(float(timeout or 1800), 60), LONGEST)
    """Copy the thread's folder to the build machine and run one command in it. An agent's command the owner did
    not allow waits for their answer in the thread. Gives {ok, code, output, where}, or {error} when refused."""
    command = str(command or "").strip()
    if not command:
        raise ValueError("command: what to run in the thread's folder on the build machine")
    cfg = config(store.workspace(wid))
    _target(cfg)
    t = store.get_thread(wid, tid)
    if not allowed(cfg, command):
        from . import gate
        why = permissions.owner_says(wid, tid, TOOL, f"{command}\non {cfg['host']}", RISK,
                                     critical=bool(gate.critical("Bash", {"command": command})))
        if why:
            return {"error": why, "refused": True}
    place = _place(wid, tid)
    _used(wid, tid)
    copy(cfg, store.thread_dir(wid, t), place)
    line = base64.b64encode(command.encode()).decode()
    try:
        r = _ssh(cfg, f"swim-run {place} {line}", timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": None, "output": f"Still running after {int(timeout)} seconds: stopped waiting.", "where": place}
    out = (r.stdout + ("\n" + r.stderr if r.stderr.strip() else "")).strip()
    return {"ok": r.returncode == 0, "code": r.returncode, "output": out[-MOST:], "cut": len(out) > MOST,
            "where": f"~/{ROOT}/{place} on {cfg['host']}"}


LONGEST = 6 * 3600  # seconds a run may be waited on (`wait`): an evaluation takes hours


def prompt(wid: str, t: dict | None = None) -> str:
    """What an agent is told, in a workspace that has a build machine; in a thread sent with !!local (`local` on it,
    commands.py), that its heavy work goes there."""
    cfg = config(store.workspace(wid))
    if not cfg["host"] or not cfg["user"]:
        return ""
    return _machine(wid, cfg) + (_local(wid, cfg) if (t or {}).get("local") else "")


def _local(wid: str, cfg: dict) -> str:
    return f"""
## This thread's heavy work runs on the build machine (the owner's !!local)
This server is small: a heavy run here (an evaluation, a test suite, a build, a linter or type check of a large project, a script that loads models or much data) fills its memory, and Swim itself stops answering. In this thread, every such run goes to `{cfg['host']}` through the build call above, never here; here only read, edit, use git and run short commands.
- One run at a time: wait for one to end before the next; never several at once, nor a loop of runs in the background.
- A run longer than a few minutes: give `"wait"` in seconds (up to {LONGEST}) with the command, and make the call in your shell's background so your turn goes on; read its answer when it ends.
- What a run writes stays there: make the command print what you need (a summary, the end of a log), since you only get its output.
- A command the owner has not allowed there waits for their answer; refused, do not run it here instead. Should the build machine not answer, say so and stop: do not fall back on this server.
"""


def _machine(wid: str, cfg: dict) -> str:
    allow = ", ".join(f"`{a.strip()}`" for a in cfg["allow"]) or "none"
    return f"""
## The build machine
This computer cannot build or run everything (a macOS app, for one). The owner's other computer, `{cfg['host']}`, can: Swim copies your working directory there as it stands (less what git ignores) and runs one command in it.
- `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json' "$SWIM_URL/api/ws/{wid}/build" -d '{{"command": "cargo build"}}'` gives `ok`, `code` and `output` (its end, where a build says what failed). It may take minutes: give the call time.
- Allowed without asking: {allow}. One command at a time, nothing chained (`;`, `&&`, `|`, `>`). Any other command waits for the owner's answer in this thread; refused, do not get it done another way.
- What it builds stays there, in the folder `where` names: to show the owner the app, open it there (`open <path to the .app>`), and say so. You do not see its screen.
- Never reach that computer yourself (ssh, scp, rsync): only through this call.
"""


def _ledger(wid: str) -> Path:
    return store.state_dir(wid) / "runs" / "buildhost.json"


def _used(wid: str, tid: str) -> None:
    """The thread built now: its folder there is in use."""
    got = dict(store.read_json(_ledger(wid)) or {})
    got[tid] = store.now()
    store.write_json(_ledger(wid), got)


def _drop(cfg: dict, place: str) -> int:
    """Remove one thread's folder on the machine (and its DerivedData). Gives the kB freed."""
    r = _ssh(cfg, f"swim-drop {place}", 300)
    if r.returncode != 0:
        raise Unset((r.stderr or r.stdout).strip()[-300:] or "the clean-up failed")
    m = re.search(r"dropped (\d+)", r.stdout)
    return int(m.group(1)) if m else 0


def drop(wid: str, tid: str) -> int:
    """An archived thread's folder, removed at once. Never fails the caller: the nightly sweep tries again."""
    cfg = config(store.workspace(wid))
    if not cfg["host"] or not cfg["user"]:
        return 0
    try:
        return _drop(cfg, _place(wid, tid))
    except (Unset, subprocess.SubprocessError, OSError) as why:
        print(f"Build machine: {wid}/{tid} not cleaned: {why}", flush=True)
        return 0


def sweep(wid: str, now: datetime | None = None) -> dict:
    """Remove what the workspace's builds left on the machine and no thread needs: the folder of a thread archived or
    gone, or that has not built for IDLE_DAYS. Gives {dropped: [{thread, why, kb}], kept, freed} (kB), or
    {old: True} when the gate there is from before, {error} when the machine does not answer."""
    cfg = config(store.workspace(wid))
    if not cfg["host"] or not cfg["user"]:
        return {"dropped": [], "kept": 0, "freed": 0}
    from . import agent
    now = now or datetime.now().astimezone()
    wsdir = _place(wid, "x").split("/")[0]
    try:
        r = _ssh(cfg, f"swim-list {wsdir}", 120)
    except (subprocess.SubprocessError, OSError) as why:
        return {"error": f"No answer from {cfg['host']}: {why}"}
    if r.returncode != 0:
        if "refused" in r.stderr:
            return {"old": True, "error": "The gate on the build machine is from before the clean-up: paste its setup line there again."}
        return {"error": (r.stderr or r.stdout).strip()[-300:] or "no answer"}
    threads = {_place(wid, t["id"]).split("/")[1]: t for t in store.list_threads(wid)}
    built = store.read_json(_ledger(wid)) or {}
    dropped, kept = [], 0
    for line in r.stdout.splitlines():
        name, _, kb = line.strip().partition(" ")
        if not name:
            continue
        t = threads.get(name)
        if t is None:
            why = "gone"
        elif t.get("archived"):
            why = "archived"
        elif agent.running(t):
            why = ""
        else:
            last = built.get(t["id"]) or t.get("updated") or ""
            try:
                why = "idle" if now - datetime.fromisoformat(last) > timedelta(days=IDLE_DAYS) else ""
            except (TypeError, ValueError):
                why = ""
        if not why:
            kept += 1
            continue
        try:
            dropped.append({"thread": t["id"] if t else name, "why": why, "kb": _drop(cfg, f"{wsdir}/{name}")})
        except (Unset, subprocess.SubprocessError, OSError) as err:
            print(f"Build machine: {wid}/{name} not cleaned: {err}", flush=True)
            kept += 1
    if dropped:
        gone = {d["thread"] for d in dropped if d["why"] != "idle"}
        if gone & set(built):
            store.write_json(_ledger(wid), {k: v for k, v in built.items() if k not in gone})
    return {"dropped": dropped, "kept": kept, "freed": sum(d["kb"] for d in dropped)}
