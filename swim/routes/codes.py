"""Verification codes from the mail (codes.py): the owner's only. An agent is refused every one of these routes."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from .. import codes

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "verification codes are the owner's alone")


@router.get("/api/codes")
def codes_due(request: Request):
    """The codes to show now, the newest first, and whether a quick look is running."""
    _owner(request)
    return {"codes": codes.due(), "watching": codes.watching()}


@router.post("/api/codes/watch")
def codes_watch(request: Request):
    """The owner is signing in somewhere: look at every mailbox every few seconds for a while."""
    _owner(request)
    return codes.watch()


@router.post("/api/codes/{cid}/gone")
def codes_gone(cid: str, request: Request):
    """Copied or dismissed."""
    _owner(request)
    codes.gone(cid)
    return {"ok": True}
