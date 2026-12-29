"""Sent and Drafts beside the Inbox's panels (mailfolders.py). Reading is anyone's of the workspace; saving, sending
and discarding a draft are the owner's click, never an agent's."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import composio, mailfolders

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner saves, sends or discards a draft")


def _said(work):
    try:
        return work()
    except composio.Error as exc:
        raise HTTPException(502, f"The mailbox did not answer: {exc}") from None


@router.get("/api/ws/{wid}/mailfolders/{kind}")
def folder(wid: str, kind: str, limit: int = mailfolders.PAGE):
    """Sent or Drafts, newest first, `limit` rows; asked of the mailbox only when the view is opened, kept a moment."""
    return mailfolders.listing(wid, kind, limit)


@router.get("/api/ws/{wid}/mailfolders/drafts/open")
def draft_open(wid: str, account: str, mid: str):
    """A draft clicked: its conversation's key when it is a reply, else the draft whole for the new-email sheet."""
    return _said(lambda: mailfolders.open_draft(wid, account, mid))


class Save(BaseModel):
    account: str
    did: str
    do: str = "draft"  # draft or send
    to: list[str] | str | None = None
    cc: list[str] | str | None = None
    bcc: list[str] | str | None = None
    subject: str = ""
    body: str = ""
    attach: list[str] = []


@router.post("/api/ws/{wid}/mailfolders/drafts/save")
def draft_save(wid: str, body: Save, request: Request):
    """A new email's draft, edited in the sheet: kept in the mailbox's drafts, or sent from there."""
    _owner(request)
    return _said(lambda: mailfolders.save_new(wid, body.account, body.did, body.do, body.model_dump(exclude={"account", "did", "do"})))


class Discard(BaseModel):
    account: str
    mid: str


@router.post("/api/ws/{wid}/mailfolders/drafts/discard")
def draft_discard(wid: str, body: Discard, request: Request):
    """Discard on a draft's row: deleted from the mailbox's drafts."""
    _owner(request)
    return _said(lambda: mailfolders.discard(wid, body.account, body.mid))
