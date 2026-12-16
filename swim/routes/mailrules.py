"""The mail rules (mailrules.py): every rule of every workspace, in Zero's Preferences.
Read by the owner and Zero's agent; editing, switching and removing a rule are the owner's: an agent is refused."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import mailrules

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner changes the mail rules")


def _reader(request: Request) -> None:
    if getattr(request.state, "agent", None) not in (None, "zero"):
        raise HTTPException(403, "the rules of every workspace are Zero's to read")


class Change(BaseModel):
    title: str | None = None
    match: str | None = None
    conditions: list[dict] | None = None
    why: str | None = None
    on: bool | None = None


@router.get("/api/mail/rules")
def rules_every(request: Request):
    _reader(request)
    return {"rules": mailrules.every()}


@router.get("/api/mail/rules/{wid}/{rid}/caught")
def rules_caught(wid: str, rid: str, request: Request):
    """The conversations a rule catches, for the owner to read before keeping, editing or removing it."""
    _reader(request)
    try:
        return {"conversations": mailrules.caught(wid, rid)}
    except KeyError:
        raise HTTPException(404, "this rule is gone")


@router.post("/api/mail/rules/{wid}/{rid}")
def rules_edit(wid: str, rid: str, body: Change, request: Request):
    """An edit, tested before it is saved: refused with why (400) when the test fails."""
    _owner(request)
    return mailrules.edit(wid, rid, body.model_dump(exclude_none=True))


@router.delete("/api/mail/rules/{wid}/{rid}")
def rules_remove(wid: str, rid: str, request: Request):
    _owner(request)
    mailrules.remove(wid, rid)
    return {"ok": True}
