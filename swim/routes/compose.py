"""Emails an agent wrote in a reply (compose.py): where they may go from, and the owner's Save draft or Send."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import compose, mailfolders
from .threads import full

router = APIRouter()


class Go(BaseModel):
    message: int
    item: int = 0
    do: Literal["draft", "send", "later", "unlater", "edit", "undo"]
    at: str = ""
    account: str = ""
    to: list[str] | str | None = None
    cc: list[str] | str | None = None
    bcc: list[str] | str | None = None
    subject: str | None = None
    body: str | None = None
    attach: list[str] | None = None  # the refs of the files the owner kept on the card


@router.get("/api/ws/{wid}/mailboxes")
def mailboxes(wid: str):
    """The mailboxes an email of this workspace may go from."""
    return compose.mailboxes(wid)


@router.post("/api/ws/{wid}/threads/{tid}/emails")
def email_go(wid: str, tid: str, body: Go, request: Request):
    """Save an email of a reply as a draft in its mailbox, or send it: the owner's click, never an agent's. `edit` keeps
    what the owner typed in the card on the message, `undo` puts back the agent's text: nothing goes."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sends an email or saves its draft")
    fields = {k: v for k, v in body.model_dump().items() if k in compose.FIELDS and v is not None}
    mailfolders.forget()  # a draft saved or a mail sent: Sent and Drafts are asked again
    return full(compose.go(wid, tid, body.message, body.item, body.do, fields, body.account, body.at))


@router.get("/api/ws/{wid}/emails/file")
def email_file(wid: str, ref: str):
    """A file an email card carries (an image of its body, an attachment), from the uploads or the knowledge base only.
    Opened in the browser it runs nothing, as an upload."""
    try:
        p = compose.path_of(wid, ref)
    except KeyError:
        raise HTTPException(404, "no such file") from None
    safe = {} if p.suffix.lower() == ".pdf" else {"Content-Security-Policy": "sandbox"}
    return FileResponse(p, filename=p.name, content_disposition_type="inline", headers=safe | {"X-Content-Type-Options": "nosniff"})


class Write(BaseModel):
    do: Literal["draft", "send", "later"]
    at: str = ""
    account: str = ""
    to: list[str] | str | None = None
    cc: list[str] | str | None = None
    bcc: list[str] | str | None = None
    subject: str = ""
    body: str = ""
    attach: list[str] = []  # files the owner added to the sheet, uploaded first: `uploads/<id>/<name>`
    html: str = ""  # the writer's text (web/mailwriter.js), in place of `body`: cleaned before it goes (richtext.clean)
    sig: bool = True  # the mailbox's signature under it


@router.post("/api/ws/{wid}/emails")
def email_write(wid: str, body: Write, request: Request):
    """A new email the owner wrote in the composer (Cmd+M): a draft in the mailbox, or sent. Never an agent's."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sends an email or saves its draft")
    mailfolders.forget()
    return compose.write(wid, body.do, body.model_dump(exclude={"do", "account", "at"}), body.account, body.at)
