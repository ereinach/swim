"""Agents apart from the server, so that Swim always comes first (remote mode, private/docs/HOSTING.md).

On a server, Swim's service names a systemd slice in `SWIM_SLICE` (`swim-agents.slice`, set up by install-server.sh with its
own memory and a small share of the processor). Each agent's run, terminal and step then starts in it (`wrap`): a build that
fills its memory is slowed or stopped there, and never slows the server, its pages nor its routines. `systemd-run --scope`
runs the command itself, so its PID, environment, folder and files are the ones Swim gave it.

Elsewhere (the Mac, a test) nothing is set and a command runs as it is; so it does when systemd-run cannot reach the user's
manager, tried again a minute later. It stays in Swim's own environment, so "Restart Swim" (an `os.execv` with it) keeps it;
what runs in the slice gets it taken out (`env -u`, the same PID): an agent never inherits it (Swim run by an agent working on
Swim, its tests). Standard library only.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time

SLICE = os.environ.get("SWIM_SLICE", "").strip()
if SLICE and not re.fullmatch(r"[A-Za-z0-9_.-]+\.slice", SLICE):
    print(f"SWIM_SLICE={SLICE!r} is not a slice's name: agents run in Swim's own group.", file=sys.stderr)
    SLICE = ""

RETRY = 60  # seconds before systemd-run is tried again, once it could not
_checked: dict = {"ok": None, "at": 0.0}


def _usable() -> bool:
    """Whether systemd-run puts a process in the slice: tried once, and again a minute after a failure."""
    if _checked["ok"] or (_checked["ok"] is False and time.monotonic() - _checked["at"] < RETRY):
        return bool(_checked["ok"])
    exe = shutil.which("systemd-run")
    ok = False
    if exe:
        try:
            ok = subprocess.run([exe, "--user", "--scope", "--quiet", "--collect", f"--slice={SLICE}", "--", "true"],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
    if not ok and _checked["ok"] is None:
        print(f"Agents run in Swim's own group: systemd-run cannot start one in {SLICE}.", file=sys.stderr)
    _checked.update(ok=ok, at=time.monotonic())
    return ok


def wrap(cmd: list, name: str = "") -> list:
    """The command, started in the agents' slice when there is one; else as it is."""
    if not SLICE or not _usable():
        return list(cmd)
    say = [f"--description=Swim: {name}"] if name else []
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--slice={SLICE}", *say, "--",
            "env", "-u", "SWIM_SLICE", *cmd]


ARENAS = 2  # glibc's malloc arenas the server may keep: one per thread by default, up to 8 per core


def lean() -> bool:
    """Few memory arenas for the server, on Linux with glibc (elsewhere, nothing). Swim runs dozens of threads, and glibc
    gives each its own arena, which keeps what it once took: a routine that read large files in a loop left the server at
    1.4 GB after a day, for some 260 MB it needs. Two arenas is the usual cure for a threaded Python server; called first,
    before any thread starts. Whether it was set."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        libc = ctypes.CDLL(None)
        return bool(libc.mallopt(-8, ARENAS))  # M_ARENA_MAX
    except (OSError, AttributeError):  # not glibc (musl has no mallopt)
        return False

