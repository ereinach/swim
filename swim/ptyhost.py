"""Holds one terminal: runs a command on a pseudo-terminal and keeps it alive without Swim.

Started detached by `terminal.py`, one per terminal. Standard library only.

    python ptyhost.py <base> <program> [arguments...]

    <base>.log    everything the command prints, as the terminal received it
    <base>.in     a named pipe Swim writes to, one JSON object per line:
                  {"d": "<base64 bytes>"} is typed into the terminal,
                  {"r": [columns, rows]} resizes it
    <base>.code   the exit code, written when the command ends

SIGTERM asks the command to end: it gets SIGTERM and a hang-up, then SIGKILL after 3 seconds.
"""
from __future__ import annotations

import base64
import fcntl
import json
import os
import pty
import select
import signal
import struct
import sys
import termios
import time


def resize(fd: int, cols: int, rows: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", max(1, rows), max(1, cols), 0, 0))


def main() -> None:
    base, argv = sys.argv[1], sys.argv[2:]
    pipe = base + ".in"
    if not os.path.exists(pipe):
        os.mkfifo(pipe, 0o600)
    ctl = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)  # read-write, so it never reports "no writer"
    pid, master = pty.fork()
    if pid == 0:
        try:
            os.execvp(argv[0], argv)
        except OSError as err:
            os.write(2, f"{argv[0]}: {err.strerror}\n".encode())
            os._exit(127)
    resize(master, 100, 30)
    kill_at = [0.0]

    def end(*_):
        groups = {pid}
        try:
            groups.add(os.tcgetpgrp(master))  # the job in the foreground of an interactive shell
        except OSError:
            pass
        for group in groups:
            for sig in (signal.SIGTERM, signal.SIGHUP):
                try:
                    os.killpg(group, sig)
                except OSError:
                    pass
        kill_at[0] = kill_at[0] or time.monotonic() + 3

    signal.signal(signal.SIGTERM, end)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    status, pending = None, b""
    with open(base + ".log", "ab", buffering=0) as log:
        while True:
            ready, _, _ = select.select([master, ctl], [], [], 0.5)
            if master in ready:
                try:
                    data = os.read(master, 65536)
                except OSError:
                    data = b""
                if not data:
                    break
                log.write(data)
            elif status is not None:
                break  # the command ended and its last output is written
            if ctl in ready:
                try:
                    pending += os.read(ctl, 65536)
                except OSError:
                    pass
                *lines, pending = pending.split(b"\n")
                for line in lines:
                    try:
                        msg = json.loads(line)
                        if "r" in msg:
                            resize(master, int(msg["r"][0]), int(msg["r"][1]))
                        if "d" in msg:
                            data = base64.b64decode(msg["d"])
                            while data:
                                data = data[os.write(master, data):]
                    except (ValueError, TypeError, IndexError, OSError):
                        pass
            if status is None:
                done, st = os.waitpid(pid, os.WNOHANG)
                if done:
                    status = st  # a background job may still hold the terminal: stop on the next quiet moment
            if kill_at[0] and time.monotonic() > kill_at[0]:
                try:
                    os.killpg(pid, signal.SIGKILL)
                except OSError:
                    pass
                kill_at[0] = time.monotonic() + 3
    if status is None:
        _, status = os.waitpid(pid, 0)
    with open(base + ".code", "w") as f:
        f.write(str(os.waitstatus_to_exitcode(status)))
    try:
        os.unlink(pipe)
    except OSError:
        pass


if __name__ == "__main__":
    main()
