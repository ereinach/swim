"""The pilot: an agent acts in its workspace's browser, through the desktop app (pilot.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import permissions, pilot, remote

router = APIRouter()


class Done(BaseModel):
    id: str
    result: dict = {}


def _desktop(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the desktop app drives the browser")


@router.post("/api/ws/{wid}/browser")
def browser_act(wid: str, command: dict, request: Request):
    """One thing to do in the workspace's browser. An agent's final-looking step waits for the owner."""
    shown = request.headers.get("x-swim-agent")
    if shown and command.get("do") in pilot.OWNER_ONLY:
        raise HTTPException(403, "only the owner touches the browser by hand")
    tid = permissions.holder(shown)[1] if shown else ""
    try:
        return pilot.act(wid, command, tid)
    except pilot.Away as why:
        raise HTTPException(503, str(why)) from None
    except pilot.Busy as why:
        raise HTTPException(409, str(why)) from None


@router.get("/api/ws/{wid}/browser/activity")
def browser_activity(wid: str, request: Request):
    """What was lately done in the workspace's browser, and by whom: for the phone, to watch an agent work."""
    if request.headers.get("x-swim-agent"):
        raise HTTPException(403, "for the owner's page")
    return {"activity": pilot.activity(wid)}


@router.get("/api/browser/next")
def browser_next(request: Request, per: str = ""):
    """The desktop app asks what to do, and waits a while for it."""
    _desktop(request)
    far = ""
    if not request.state.local:  # the window is on another machine: where it reaches Swim
        scheme = "https" if remote.secure(request.headers, request.url.scheme) else "http"
        far = f"{scheme}://{request.headers.get('host', '')}"
    return pilot.next(far=far, per=per == "thread") or {}


@router.post("/api/browser/done")
def browser_done(body: Done, request: Request):
    _desktop(request)
    pilot.done(body.id, body.result)
    return {"ok": True}
