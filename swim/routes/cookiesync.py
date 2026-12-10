"""Browser profiles synced (cookiesync.py): the owner adds and removes them, the desktop app reads the plan and says
how each sync went. An agent is refused all of it: it never widens its own reach, nor learns what the owner browses."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import cookiesync, store

router = APIRouter()


class Add(BaseModel):
    browser: str
    profile: str
    name: str = ""
    account: str = ""
    wid: str = "zero"  # the workspace it is added from: ticked there


class Outcome(BaseModel):
    count: int = 0
    error: str = ""


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner and the desktop app sync a browser")


@router.post("/api/browsers")
def browsers_add(body: Add, request: Request):
    _owner(request)
    if not any(w["id"] == body.wid for w in store.workspaces()):
        raise HTTPException(404, "no such workspace")
    try:
        return cookiesync.add(body.browser, body.profile, body.name, body.account, body.wid)
    except ValueError as why:
        raise HTTPException(400, str(why)) from None


@router.delete("/api/browsers/{pid}")
def browsers_remove(pid: str, request: Request):
    _owner(request)
    if not cookiesync.remove(pid):
        raise HTTPException(404, "not synced")
    return {"ok": True}


@router.get("/api/browsers/plan")
def browsers_plan(request: Request):
    """For the desktop app: each profile synced and the workspaces it goes to."""
    _owner(request)
    return {"plan": cookiesync.plan()}


@router.post("/api/browsers/{pid}/synced")
def browsers_synced(pid: str, body: Outcome, request: Request):
    _owner(request)
    try:
        return cookiesync.synced(pid, body.count, body.error)
    except ValueError as why:
        raise HTTPException(404, str(why)) from None
