"""Lessons: what a specialist changed in how it works because it learned, said to the owner.

A specialist edits its own folder and its skills as it works (agents.py). A turn that changed more than its
scratchpad and its journal (Swim writes the journal; the scratchpad is what it noticed, not how it works) is a
lesson: the reply's `Learned: <what it changed, and why>` line is taken out of the reply and kept as what it learned,
with the files it changed and the commits that hold them, so one Undo takes the whole lesson back.

Kept per workspace (where the thread ran) in `.swim/runs/lessons.json`, never committed:

    {"lessons": [{id, agent, at, what, files, commits: [{where, id}], thread, message, undone}],
     "seen": {<agent id>: <when the owner last looked at its lessons>}}

A lesson is new until the owner opens the agent's page (`seen`, a POST of the page's, never a read). The counts
(`unseen`) go to the page in /api/state: the Agents tab of Preferences and each specialist's row and page show them.
Standard library only.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime
from pathlib import Path

from . import store

LINE = re.compile(r"^[ \t]*Learned:[ \t]*(.+?)[ \t]*$\n?", re.M)
NOT_LESSONS = ("journal.md", "scratchpad.md")  # changed every turn, or only what it noticed
KEEP = 300  # lessons kept per workspace, newest


def said(text: str) -> tuple[str, str]:
    """The reply without its `Learned:` lines, and what the last one says."""
    found = LINE.findall(text or "")
    return (LINE.sub("", text).strip(), " ".join(found[-1].split())) if found else (text, "")


def counts(files: list[str]) -> list[str]:
    """The files of a turn's changes that say how the agent works."""
    return [f for f in files if f.startswith("library: ") or f.removeprefix("this project: ") not in NOT_LESSONS]


def _path(wid: str) -> Path:
    return store.state_dir(wid) / "runs" / "lessons.json"


def _read(wid: str) -> dict:
    data = store.read_json(_path(wid), None) or {}
    return {"lessons": data.get("lessons") or [], "seen": data.get("seen") or {}}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def add(wid: str, aid: str, what: str, files: list[str], commits: list[dict], tid: str) -> dict:
    """Keep one lesson. Returns it."""
    lesson = {"id": "l-" + secrets.token_hex(5), "agent": aid, "at": _now(), "what": what[:600], "files": files,
              "commits": commits, "thread": tid, "message": None, "undone": False}
    with store.lock:
        data = _read(wid)
        data["lessons"] = (data["lessons"] + [lesson])[-KEEP:]
        store.write_json(_path(wid), data)
    return lesson


def placed(wid: str, lid: str, message: int) -> None:
    """Say which message of its thread a lesson is shown under, once that message is written."""
    with store.lock:
        data = _read(wid)
        for l in data["lessons"]:
            if l["id"] == lid:
                l["message"] = message
                store.write_json(_path(wid), data)
                return


def _new(l: dict, seen: dict) -> bool:
    return not l.get("undone") and l["at"] > (seen.get(l["agent"]) or "")


def unseen(wid: str) -> dict[str, int]:
    """New lessons per agent: what the owner has not looked at yet."""
    data, out = _read(wid), {}
    for l in data["lessons"]:
        if _new(l, data["seen"]):
            out[l["agent"]] = out.get(l["agent"], 0) + 1
    return out


def of(wid: str, aid: str, limit: int = 30) -> list[dict]:
    """An agent's lessons in this workspace, newest first, each saying whether it is new."""
    data = _read(wid)
    mine = [{**l, "new": _new(l, data["seen"])} for l in data["lessons"] if l["agent"] == aid]
    return mine[::-1][:limit]


def seen(wid: str, aid: str) -> None:
    """The owner looked at the agent's lessons. Written only when one was new, so a page can call it each time."""
    with store.lock:
        data = _read(wid)
        if not any(l["agent"] == aid and _new(l, data["seen"]) for l in data["lessons"]):
            return
        data["seen"][aid] = _now()
        store.write_json(_path(wid), data)


def undo(wid: str, aid: str, lid: str) -> dict:
    """Take a lesson back: each of its commits undone (agents.undo), newest first. Marks it, and the message it
    is shown under."""
    from . import agents
    data = _read(wid)
    lesson = next((l for l in data["lessons"] if l["id"] == lid and l["agent"] == aid), None)
    if lesson is None:
        raise KeyError(lid)
    if not lesson.get("undone"):
        for c in reversed(lesson["commits"]):
            agents.undo(wid, aid, c["id"], c["where"])
    with store.lock:
        data = _read(wid)
        for l in data["lessons"]:
            if l["id"] == lid:
                l["undone"] = True
        store.write_json(_path(wid), data)
        if lesson.get("thread") and lesson.get("message") is not None:
            try:
                t = store.get_thread(wid, lesson["thread"])
                for m in t["messages"]:
                    if m.get("id") == lesson["message"] and (m.get("lesson") or {}).get("id") == lid:
                        m["lesson"]["undone"] = True
                        store.save_thread(t)
            except (KeyError, FileNotFoundError):
                pass  # the thread is gone: the lesson is still undone
    return {**lesson, "undone": True}
