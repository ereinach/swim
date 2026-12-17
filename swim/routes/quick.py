"""The quick bar (quick.py): its page, and its conversation with Zero's Main.

The routes are Zero's (`/api/ws/zero/quick…`): its agent may call `stay` on the conversation it is in. The rest is the owner's.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import commands, habits, quick, store
from .common import WEB
from .threads import _files, _send, full

router = APIRouter()


class Start(BaseModel):
    text: str = ""
    files: list[str] = []


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "the quick bar is the owner's")


@router.get("/quick")
@router.get("/quick/")
def page():
    """The bar's page, which the desktop app shows in its floating window."""
    return FileResponse(WEB / "quick" / "index.html")


@router.get("/api/ws/zero/quick")
def current():
    """The bar's conversation if it is still held, without taking it up again: null, or the thread."""
    t = quick.current()
    return {"thread": full(t) if t else None, "hold": int(quick.HOLD.total_seconds())}


@router.get("/api/ws/zero/quick/keys")
def keys():
    """The keys that open the bar, for the desktop window (Settings → General → Quick bar)."""
    from .. import settings
    return {"keys": settings.preferences()["quick_keys"]}


@router.get("/api/ws/zero/quick/find")
def find(q: str, request: Request):
    """Go to: what matches the words typed, across every workspace (no model)."""
    _owner(request)
    return {"found": quick.find(q)}


@router.get("/api/ws/zero/quick/recent")
def recent(request: Request):
    """The bar's last conversations, listed under its box."""
    _owner(request)
    return {"recent": quick.recent()}


@router.post("/api/ws/zero/quick/{tid}/resume")
def resume(tid: str, request: Request):
    """A past conversation of the bar taken up again in it."""
    _owner(request)
    try:
        return {"thread": full(quick.resume(tid))}
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/api/ws/zero/quick/open")
def open_bar(request: Request):
    """The bar opens: the conversation closed less than five minutes ago is taken up again."""
    _owner(request)
    t = quick.open_bar()
    return {"thread": full(t) if t else None}


@router.post("/api/ws/zero/quick")
def start(body: Start, request: Request):
    """A new conversation in the bar: with text, Zero's Main starts on it; with none, it waits (the owner talks)."""
    _owner(request)
    files = _files(quick.WID, body.files)
    text, cmds = commands.parse(body.text)
    t = quick.start(text, files)
    if not t["messages"]:
        return full(t)
    habits.happened(quick.WID, "thread.started", text, t["id"])
    return full(_send(quick.WID, t, cmds))


@router.post("/api/ws/zero/quick/{tid}/close")
def close(tid: str, request: Request, done: bool = False):
    """The bar closed (held five minutes), or the owner started a new conversation (`done`: not taken up again)."""
    _owner(request)
    return {"thread": full(quick.close(tid, done))}


@router.post("/api/ws/zero/quick/{tid}/keep")
def keep(tid: str, request: Request):
    """Make it a thread: Zero's Main is asked to start it in the project it is about, or to keep it in Zero."""
    _owner(request)
    quick.get(tid)
    t = store.add_message(quick.WID, tid, "You", "user", quick.KEEP, pending=True, extra={"keep": True})
    return full(_send(quick.WID, t, []))


@router.post("/api/ws/zero/quick/{tid}/stay")
def stay(tid: str):
    """Kept in Zero: the conversation shows with Zero's threads. Zero's Main calls it, or the owner."""
    return full(quick.stay(tid))
