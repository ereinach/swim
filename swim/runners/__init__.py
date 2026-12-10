"""Runners: the command-line agents a thread's turn runs on. One module per runner, one entry of RUNNERS each.

A runner knows its own program: the command line a turn starts (`command`, from a `job`, the same dict
for every runner, built by agent.start) and, for a runner newer than Claude Code, how to read its event
stream (`read`: one event in, a list of neutral events out, followed by agent._follow).

Claude Code is the first runner, and its stream is still read where it always was (agent._tail): its
shape is the one Swim was built on. Codex reads into the neutral shape:

    {"kind": "session", "id": ...}                     the conversation's id, to resume it next turn
    {"kind": "activity", "text": ...}                  what it is doing, shown on the thread
    {"kind": "text", "text": ...}                      something it said; the last one is the reply
    {"kind": "tool", "name": ..., "input": {...}}      a tool call, in Claude Code's names (consulted.py)
    {"kind": "command", "command": ...}                a shell command it ran (the owner's habits)
    {"kind": "tokens", "input": .., "cached": .., "output": ..}
    {"kind": "error", "text": ...}                     a notice that may pass (a reconnect)
    {"kind": "done", "error": None or text}            the turn is over

Standard library only.
"""
from __future__ import annotations

import shutil

from . import claude, codex

RUNNERS = {"claude": claude, "codex": codex}
DEFAULT = "claude"


def get(name: str | None):
    return RUNNERS.get(name or DEFAULT) or RUNNERS[DEFAULT]


def listing() -> list[dict]:
    """Each runner, its name and whether its program is on this computer's PATH."""
    return [{"id": k, "name": m.NAME, "installed": bool(shutil.which(m.PROGRAM)), "program": m.PROGRAM}
            for k, m in RUNNERS.items()]
