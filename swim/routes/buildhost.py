"""The build machine (buildhost.py): the owner sets it and checks it; an agent of the workspace runs a command on it."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import buildhost, permissions, store

router = APIRouter()


class Machine(BaseModel):
    host: str = ""
    user: str = ""
    allow: list[str] | str = []


class Run(BaseModel):
    command: str
    thread: str = ""  # the owner's call names its thread; an agent's is its own
    wait: int = 0  # seconds to wait for it, up to buildhost.LONGEST; 0: half an hour


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sets the build machine")


@router.get("/api/ws/{wid}/buildhost")
def machine(wid: str, request: Request):
    _owner(request)
    cfg = buildhost.config(store.workspace(wid))
    return {**cfg, "install": buildhost.install(), "suggested": buildhost.DEFAULT_ALLOW, "idle": buildhost.IDLE_DAYS}


@router.put("/api/ws/{wid}/buildhost")
def machine_set(wid: str, body: Machine, request: Request):
    _owner(request)
    store.update_workspace(wid, {"buildhost": buildhost.clean(body.model_dump())})
    return buildhost.config(store.workspace(wid))


@router.post("/api/ws/{wid}/buildhost/check")
def machine_check(wid: str, request: Request):
    _owner(request)
    return buildhost.check(store.workspace(wid))


@router.post("/api/ws/{wid}/buildhost/clean")
def machine_clean(wid: str, request: Request):
    """Clean up now what the builds left there and no thread needs (Tidy does it each night)."""
    _owner(request)
    return buildhost.sweep(wid)


@router.post("/api/ws/{wid}/build")
def build(wid: str, body: Run, request: Request):
    """Copy the thread's folder to the build machine and run one command there. Not allowed by the owner: asked first."""
    shown = request.headers.get("x-swim-agent")
    tid = permissions.holder(shown)[1] if shown else body.thread
    if not tid:
        raise HTTPException(400, "thread: whose folder to build")
    try:
        return buildhost.run(wid, tid, body.command, body.wait or 1800)
    except buildhost.Unset as why:
        raise HTTPException(503, str(why)) from None
