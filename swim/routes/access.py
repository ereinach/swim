"""Access (access.py): the ticks that say which workspace may use an account, a connection or a key."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import access, directory

router = APIRouter()


class Grant(BaseModel):
    kind: str  # account, connection, key or browser
    ids: list[str]  # one thing, or the accounts of one identity ticked together
    on: bool


@router.post("/api/ws/{wid}/access")
def grant(wid: str, body: Grant, request: Request):
    """Tick (or untick) things in a workspace. Only the owner: an agent does not widen its own reach."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner says what a workspace may use")
    access.grant(wid, body.kind, body.ids, body.on)
    if body.kind == "account":  # a mailbox ticked: read who the owner wrote to
        directory.start(wid)
    return {"ok": True}
