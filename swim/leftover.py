"""Left running: what a thread's agent started and left behind once its turn ended (an experiment, a dev server, a watcher).

Every agent's run carries its workspace and thread in its environment (`SWIM_WS`, `SWIM_THREAD`, agent.py), and whatever
it starts inherits them, even once it outlives the run. So a process of this computer's user that holds them, of a
thread whose turn is not running, was left running by that thread. Terminals and steps carry neither: the owner's
shells are never listed. Read on demand, never kept: on Linux from /proc, elsewhere from `ps` (its `-E` adds each
process's environment after its command).

Nothing is stopped by itself: an experiment that runs for hours is often the point. The owner sees each one, with its
memory, its age and the thread it came from, and stops it with a click (`stop`, the owner's only); the thread's agent is
told at its next turn what it left running (`prompt`). Standard library only.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime

TAG = re.compile(r"(?:^|\s)SWIM_(WS|THREAD)=(\S+)")
SHOWN = 200  # characters of a command shown
WAIT = 3.0  # seconds a process is given to end before it is killed


def _linux() -> list[dict]:
    """Every process of this user with Swim's tag, from /proc."""
    out, uid = [], os.getuid()
    try:
        ticks, boot = os.sysconf("SC_CLK_TCK"), next(float(line.split()[1]) for line in open("/proc/stat") if line.startswith("btime"))
        page = os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, StopIteration):
        return []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        d = f"/proc/{name}"
        try:
            if os.stat(d).st_uid != uid:
                continue
            with open(f"{d}/environ", "rb") as f:
                env = f.read()
            if b"SWIM_THREAD=" not in env:
                continue
            tags = dict(x.split(b"=", 1) for x in env.split(b"\0") if x.startswith((b"SWIM_WS=", b"SWIM_THREAD=")))
            with open(f"{d}/stat") as f:
                stat = f.read()
            rest = stat[stat.rindex(")") + 2:].split()  # the name may hold spaces and parentheses
            with open(f"{d}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            with open(f"{d}/statm") as f:
                rss = int(f.read().split()[1]) * page
        except (OSError, ValueError, IndexError):  # gone meanwhile, or not ours to read
            continue
        out.append({"pid": int(name), "ppid": int(rest[1]), "state": rest[0], "rss": rss,
                    "start": boot + int(rest[19]) / ticks, "command": cmd,
                    "ws": tags.get(b"SWIM_WS", b"").decode(), "thread": tags.get(b"SWIM_THREAD", b"").decode()})
    return out


def _seconds(etime: str) -> int:
    """`ps`'s elapsed time, [[dd-]hh:]mm:ss, in seconds."""
    days, _, clock = etime.strip().rpartition("-")
    parts = [int(p) for p in clock.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return int(days or 0) * 86400 + parts[0] * 3600 + parts[1] * 60 + parts[2]


def _ps() -> list[dict]:
    """The same from `ps` (macOS, the BSDs): once with each environment to find the tag, once without for the command."""
    try:
        tagged = subprocess.run(["ps", "-Eww", "-U", str(os.getuid()), "-o", "pid=,command="],
                                capture_output=True, text=True, timeout=10).stdout
        plain = subprocess.run(["ps", "-ww", "-U", str(os.getuid()), "-o", "pid=,ppid=,rss=,etime=,state=,command="],
                               capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    tags: dict[int, dict] = {}
    for line in tagged.splitlines():
        pid, _, text = line.strip().partition(" ")
        if "SWIM_THREAD=" in text and pid.isdigit():
            tags[int(pid)] = {k: v for k, v in TAG.findall(text)}
    out, now = [], time.time()
    for line in plain.splitlines():
        f = line.split(None, 5)
        if len(f) < 6 or not f[0].isdigit() or int(f[0]) not in tags:
            continue
        t = tags[int(f[0])]
        out.append({"pid": int(f[0]), "ppid": int(f[1]), "state": f[4][:1], "rss": int(f[2]) * 1024,
                    "start": now - _seconds(f[3]), "command": f[5], "ws": t.get("WS", ""), "thread": t.get("THREAD", "")})
    return out


def processes() -> list[dict]:
    """Every live process of this user that an agent's run started (it or what it started), the server's own aside."""
    if sys.platform == "win32":
        return []
    found = _linux() if os.path.isdir("/proc/self") and sys.platform.startswith("linux") else _ps()
    me = os.getpid()
    return [p for p in found if p["pid"] != me and p["state"] not in ("Z", "X") and p["ws"] and p["thread"]]


def _gather(found: list[dict]) -> list[dict]:
    """The processes as the owner reads them: one entry per process started on its own (its parent is no tagged process
    of the same thread), with the memory of all it started under it."""
    by_pid = {p["pid"]: p for p in found}
    kids: dict[int, list[int]] = {}
    for p in found:
        kids.setdefault(p["ppid"], []).append(p["pid"])

    def tree(pid: int) -> list[int]:
        out, todo = [], [pid]
        while todo:
            x = todo.pop()
            out.append(x)
            todo += [k for k in kids.get(x, []) if k in by_pid and by_pid[k]["thread"] == by_pid[pid]["thread"]]
        return out

    tops = []
    for p in found:
        parent = by_pid.get(p["ppid"])
        if parent and parent["thread"] == p["thread"]:
            continue
        under = tree(p["pid"])
        tops.append({"pid": p["pid"], "workspace": p["ws"], "thread": p["thread"], "command": p["command"][:SHOWN],
                     "since": datetime.fromtimestamp(p["start"]).astimezone().isoformat(timespec="seconds"),
                     "mb": round(sum(by_pid[x]["rss"] for x in under) / 2**20), "count": len(under)})
    return sorted(tops, key=lambda x: -x["mb"])


def _idle(wid: str, tid: str) -> tuple[bool, str]:
    """Whether a thread's turn is over (its processes are then left behind), and its title. A thread gone is over."""
    from . import store
    try:
        t = store.get_thread(wid, tid)
    except (KeyError, FileNotFoundError, ValueError):
        return True, ""
    return not t.get("run"), t.get("title", "")


def left(wid: str | None = None) -> list[dict]:
    """What threads left running: in one workspace, or in all (None, Zero's view), the largest first. The processes of
    a thread at work are its turn's own, not listed."""
    out, seen = [], {}
    for x in _gather(processes()):
        if wid and x["workspace"] != wid:
            continue
        k = (x["workspace"], x["thread"])
        if k not in seen:
            seen[k] = _idle(*k)
        over, title = seen[k]
        if over:
            out.append({**x, "title": title})
    return out


def stop(wid: str | None, pid: int) -> dict:
    """End a process left running and all it started under it: asked to end, then killed after WAIT seconds. Only one
    that is listed now (`left`), of this workspace unless asked from Zero: never any other process of the computer."""
    found = processes()
    mine = next((x for x in left(wid) if x["pid"] == pid), None)
    if not mine:
        raise KeyError(pid)
    under = {p["pid"] for p in found if p["thread"] == mine["thread"]}
    kids: dict[int, list[int]] = {}
    for p in found:
        kids.setdefault(p["ppid"], []).append(p["pid"])
    todo, pids = [pid], []
    while todo:
        x = todo.pop()
        pids.append(x)
        todo += [k for k in kids.get(x, []) if k in under]
    for x in pids:
        try:
            os.kill(x, signal.SIGTERM)
        except OSError:
            pass
    end = time.monotonic() + WAIT
    while time.monotonic() < end and any(_alive(x) for x in pids):
        time.sleep(0.1)
    killed = 0
    for x in pids:
        if _alive(x):
            try:
                os.kill(x, signal.SIGKILL)
                killed += 1
            except OSError:
                pass
    return {"ok": True, "stopped": len(pids), "killed": killed, "mb": mine["mb"]}


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # a zombie answers too: it ended
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] not in ("Z", "X")
    except OSError:
        return True


def prompt(wid: str, tid: str) -> str:
    """What this thread's earlier turns left running, for its agent: said only when there is some."""
    if not tid:
        return ""
    try:
        mine = [x for x in _gather(processes()) if x["workspace"] == wid and x["thread"] == tid]
    except Exception:
        return ""
    if not mine:
        return ""
    lines = "\n".join(f"- pid {x['pid']}, since {x['since'][:16].replace('T', ' ')}, {x['mb']} MB: `{x['command'][:120]}`"
                      for x in mine)
    return f"""
## Left running by your earlier turns
These processes you started are still running, and hold the machine's memory:
{lines}
Stop what is no longer needed (`kill <pid>`, it and what it started), and say in your reply what you keep running and why.
The owner sees them in Preferences → Agents, and can stop them there.
"""
