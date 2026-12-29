"""The writer (mailwrite.py, web/mailwriter.js): what it writes from and to, a reply kept and sent, the reply H2H
prepared, AI on a passage. Under /writer/, not /mail/<ck>, which takes any word after mail/. Every route but the
lists is the owner's: an agent is refused."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import mailwrite
from .common import fast

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner writes mail or asks for it to be rewritten")


@router.get("/api/ws/{wid}/writer/boxes")
def writer_boxes(wid: str):
    """The mailboxes to write from, each with its address and its signature. Gmail's asked once per account per half hour."""
    return mailwrite.boxes(wid)


@router.get("/api/ws/{wid}/writer/contacts")
def writer_contacts(wid: str, request: Request):
    """Who to write to, the latest first, made once per workspace every ten minutes; the page filters it as the owner types."""
    _owner(request)
    return fast({"contacts": mailwrite.contacts(wid)})


class Keep(BaseModel):
    do: str = "reply"  # reply, all, forward, or draft (a draft of the conversation opened again)
    mk: str = ""
    did: str = ""
    to: list[str] = []
    cc: list[str] = []
    bcc: list[str] = []
    html: str = ""
    sig: bool = True
    quote: bool = True
    attach: list[str] = []
    send: bool = False
    prepared: dict | None = None  # {thread, message, item}: the H2H card it came from


@router.post("/api/ws/{wid}/writer/{ck}/keep")
def writer_keep(wid: str, ck: str, body: Keep, request: Request):
    """A reply kept in the mailbox's drafts as the owner writes it, or sent from there: the owner's click only."""
    _owner(request)
    return mailwrite.keep(wid, ck, body.model_dump())


@router.get("/api/ws/{wid}/writer/{ck}/prepared")
def writer_prepared(wid: str, ck: str, request: Request):
    """The reply H2H has ready for this conversation, for the writer to open with; {} when none waits."""
    _owner(request)
    return mailwrite.prepared(wid, ck)


class Rewrite(BaseModel):
    ck: str = ""
    passage: str
    instruction: str
    email: str = ""


@router.post("/api/ws/{wid}/writer/rewrite")
def writer_rewrite(wid: str, body: Rewrite, request: Request):
    """A passage the owner selected, rewritten as they ask: one step on Haiku, on their click."""
    _owner(request)
    return {"text": mailwrite.rewrite(wid, body.ck, body.passage, body.instruction, body.email)}


class Draft(BaseModel):
    ck: str
    say: str = ""


@router.post("/api/ws/{wid}/writer/draft")
def writer_draft(wid: str, body: Draft, request: Request):
    """Draft a reply: one step on Haiku, on the owner's click. Written into the writer, never sent."""
    _owner(request)
    text = mailwrite.draft(wid, body.ck, body.say)
    return {"text": text, "html": mailwrite.html_of(text)}


class Signature(BaseModel):
    account: str
    text: str = ""


@router.get("/api/writer/signatures")
def writer_signatures(request: Request):
    """The signatures the owner wrote, by mailbox."""
    _owner(request)
    return mailwrite.signatures()


@router.put("/api/writer/signatures")
def writer_signature(body: Signature, request: Request):
    """The owner's own signature for a mailbox (Outlook's API has none; for Gmail it wins over Gmail's)."""
    _owner(request)
    from .. import mailboxes
    mailboxes._SENDERS.pop(body.account, None)
    return mailwrite.set_signature(body.account, body.text)
