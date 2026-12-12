"""Shared sign-ins: the sites a workspace lets the server's browser use (signins.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import headless, signins, store

router = APIRouter()

# The owner shares a site from the lock in the browser's bar; the desktop app then keeps its sign-in in step.
# Both call without an agent's badge. An agent is refused all of it: a sign-in is never an agent's to read.


class Share(BaseModel):
    url: str


class State(BaseModel):
    cookies: list[dict] = []
    origins: list[dict] = []
    agent: str = ""


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner and the desktop app share a sign-in")


def _ws(wid: str) -> None:
    if not any(w["id"] == wid for w in store.workspaces()):
        raise HTTPException(404, "no such workspace")


@router.get("/api/ws/{wid}/signins")
def signins_list(wid: str, request: Request, url: str = ""):
    """The sites this workspace shares, and for the lock: whether this Swim has a browser of its own (`can`), the
    site of the address on screen (`site`) and why it may not be shared (`refused`)."""
    _owner(request)
    _ws(wid)
    of = signins.site(url) if url else ""
    return {"can": headless.ready(), "sites": signins.listing(wid), "site": of, "refused": signins.refused(of) if of else ""}


@router.post("/api/ws/{wid}/signins")
def signins_share(wid: str, body: Share, request: Request):
    _owner(request)
    _ws(wid)
    try:
        return signins.share(wid, body.url)
    except ValueError as why:
        raise HTTPException(400, str(why)) from None


@router.delete("/api/ws/{wid}/signins/{site}")
def signins_stop(wid: str, site: str, request: Request):
    _owner(request)
    _ws(wid)
    if not signins.stop(wid, site):
        raise HTTPException(404, "not shared")
    for w in signins.sharers(wid):  # its projects' browsers use the same sign-ins
        headless.forget(w)
    return {"ok": True}


@router.get("/api/signins/plan")
def signins_plan(request: Request):
    """For the desktop app: every workspace's shared sites, each with its `rev` and who changed it last."""
    _owner(request)
    return {"plan": signins.plan()}


@router.get("/api/ws/{wid}/signins/{site}/state")
def signins_state(wid: str, site: str, request: Request):
    """For the desktop app: a shared site's sign-in as the server holds it."""
    _owner(request)
    got = signins.load(wid, site)
    if not got:
        raise HTTPException(404, "not shared")
    return {"rev": got["rev"], "by": got["by"], "cookies": got["cookies"], "origins": got["origins"]}


@router.post("/api/ws/{wid}/signins/{site}/state")
def signins_put(wid: str, site: str, body: State, request: Request):
    """From the desktop app: the site's sign-in as the Mac's profile holds it now."""
    _owner(request)
    try:
        was = (signins.load(wid, site) or {}).get("rev")
        got = signins.put(wid, site, body.cookies, body.origins, "mac", body.agent)
    except ValueError as why:
        raise HTTPException(404, str(why)) from None
    if got["rev"] != was:
        for w in signins.sharers(wid):  # the server's browser starts again from the new sign-in, its projects' too
            headless.forget(w)
    return got
