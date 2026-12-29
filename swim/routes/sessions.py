"""Web sessions (sessions.py) and where their conversations go (routing.py)."""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import mail, routing, sessions

router = APIRouter()

# The desktop app reads the sessions and hands them here: a call without an agent's badge, as the owner's.
# An agent is refused everything but reading: what a session says, and where a conversation went.


class Report(BaseModel):
    signed: bool
    error: str = ""
    pushback: bool = False


class Push(BaseModel):
    me: dict = {}
    conversations: list[dict] = []
    messages: list[dict] = []


class Sent(BaseModel):
    id: str
    ok: bool
    error: str = ""


class On(BaseModel):
    on: bool


class Place(BaseModel):
    account: str
    conversation: str
    to: list[str]
    grant: list[str] = []  # workspaces that do not read the account yet: it is ticked there first


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner and the desktop app change a web session")


def _service(service: str) -> str:
    if service not in sessions.SERVICES:
        raise HTTPException(404, "no such service")
    return service


@router.get("/api/sessions/plan")
def sessions_plan(request: Request):
    """What the desktop app does: per workspace profile, what to read and which of Zero's sign-ins to copy."""
    _owner(request)
    return sessions.plan()


@router.post("/api/sessions/{wid}/{service}/report")
def sessions_report(wid: str, service: str, body: Report, request: Request):
    _owner(request)
    return sessions.report(wid, _service(service), body.signed, body.error, body.pushback)


@router.post("/api/sessions/{wid}/{service}/push")
def sessions_push(wid: str, service: str, body: Push, request: Request):
    """What a read brought. The Inbox of each workspace that reads it is brought up to date."""
    _owner(request)
    new, changed = sessions.push(wid, _service(service), body.me, body.conversations, body.messages)
    if changed and "PYTEST_CURRENT_TEST" not in os.environ:  # the same as the last look: the Inbox has nothing to fetch
        for w in sessions.readers(sessions.account(wid, service)):
            mail.run(w)
    return {"new": new}


@router.post("/api/sessions/{wid}/{service}/sent")
def sessions_sent(wid: str, service: str, body: Sent, request: Request):
    """The desktop app says how a reply it sent went."""
    _owner(request)
    return sessions.sent(wid, _service(service), body.id, body.ok, body.error)


@router.get("/api/ws/{wid}/sessions")
def sessions_public(wid: str):
    return sessions.public(wid)


@router.post("/api/ws/{wid}/sessions/{service}/on")
def sessions_on(wid: str, service: str, body: On, request: Request):
    """Read this workspace's own sign-in, or stop."""
    _owner(request)
    sessions.switch(wid, _service(service), body.on)
    return sessions.public(wid)


@router.delete("/api/ws/{wid}/sessions/{service}")
def sessions_remove(wid: str, service: str, request: Request):
    """Remove it: forget what was read, and sign out of it in the desktop app."""
    _owner(request)
    sessions.remove(wid, _service(service))
    return sessions.public(wid)


@router.post("/api/ws/{wid}/sessions/{service}/now")
def sessions_now(wid: str, service: str, request: Request):
    """Read at the desktop app's next look, within a minute, rather than in 15."""
    _owner(request)
    sessions.read_now(wid, _service(service))
    return sessions.public(wid)


@router.post("/api/ws/{wid}/routing")
def routing_place(wid: str, body: Place, request: Request):
    """Right or Fix: the owner's word on which workspaces a conversation goes to."""
    _owner(request)
    for w in body.grant:
        routing.grant(body.account, w)
    return routing.fix(body.account, body.conversation, body.to)
