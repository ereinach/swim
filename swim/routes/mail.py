"""Mail in the Inbox and its triage."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from .. import focus, mail
from .common import fast

router = APIRouter()

# The workspace's mailboxes in its Inbox (mail.py). Deciding on mail is the owner's: an agent is refused.

class Decision(BaseModel):
    do: str  # in, skip or spam
    note: str = ""  # the owner's comment: why, for the next sorts to learn from


class Draft(BaseModel):
    text: str = ""


class Send(BaseModel):
    do: str  # reply, all or forward
    to: list[str] = []
    cc: list[str] = []
    text: str = ""


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sorts mail")


@router.get("/api/ws/{wid}/mail")
def mail_inbox(wid: str, archived: bool = False, panel: str = "", limit: int = -1, q: str = ""):
    """The Inbox's conversations, newest first, with each panel's counts and the mail's status. `panel` gives only the
    one on screen (Primary takes the ones in focus too; one that is gone gives Primary), `limit` only that many of
    them (0: the status alone), and `more` says how many are left out: Zero's mail is thousands of conversations,
    megabytes the page asked for and drew at each refresh. `q` searches every panel instead."""
    focused, rows = focus.picked(wid), mail.inbox(wid, archived)
    panels: dict[str, dict] = {}  # each panel's conversations and how many are unread, for its tab
    for r in rows:
        p = panels.setdefault(r["panel"], {"count": 0, "unread": 0})
        p["count"] += 1
        p["unread"] += r["unread"]
    if q.strip():  # a search looks in every panel: the sender, the subject and the start of the text
        words = q.lower().split()
        rows = [r for r in rows if all(w in f"{r['from']} {r['subject']} {r['snippet']}".lower() for w in words)]
        panel = ""
    elif panel:
        panel = panel if panel in panels else "primary"
        rows = [r for r in rows if r["panel"] == panel or (panel == "primary" and r["key"] in focused)]
    shown = rows if limit < 0 else rows[:limit]
    return fast({"conversations": [{**r, "focus": focused.get(r["key"], "")} for r in shown], "panels": panels,
                 "panel": panel, "more": len(rows) - len(shown), **mail.status(wid)})


@router.post("/api/ws/{wid}/mail/check")
def mail_check(wid: str, request: Request, sort: bool = False, backfill: int = 0):
    """Fetch now; `sort` sorts too, `backfill` sorts again that many hours back, whatever the playhead."""
    _owner(request)
    return {"started": mail.run(wid, force=sort, backfill=max(0, min(backfill, 24 * 90))), **mail.status(wid)}


@router.get("/api/ws/{wid}/mail/triage")
def mail_queue(wid: str):
    return {"cards": mail.queue(wid), **mail.status(wid)}


@router.post("/api/ws/{wid}/mail/triage/later")
def mail_later(wid: str, request: Request):
    _owner(request)
    return mail.later(wid)


class Lessons(BaseModel):
    lessons: list[str]


@router.put("/api/ws/{wid}/mail/lessons")
def mail_lessons(wid: str, body: Lessons, request: Request):
    _owner(request)
    return mail.set_lessons(wid, body.lessons)


@router.post("/api/ws/{wid}/mail/triage/{iid}")
def mail_decide(wid: str, iid: str, body: Decision, request: Request):
    _owner(request)
    return mail.decide(wid, iid, body.do, body.note)


@router.get("/api/ws/{wid}/mail/message/{mk}")
def mail_message(wid: str, mk: str):
    """One message whole, with its HTML: what a triage card shows."""
    return mail.message(wid, mk)


@router.get("/api/ws/{wid}/mail/file/{mk}/{n}")
def mail_file(wid: str, mk: str, n: int):
    """An image a message shows inline (`cid:`), fetched from the mailbox once."""
    data, kind = mail.file(wid, mk, n)
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/api/ws/{wid}/mail/{ck}")
def mail_conversation(wid: str, ck: str, request: Request):
    """A conversation. The owner opening it marks it read, here and on its mailbox; an agent reading it does not."""
    return mail.conversation(wid, ck, read=not getattr(request.state, "agent", None), whole=True)


@router.post("/api/ws/{wid}/mail/{ck}/send")
def mail_send(wid: str, ck: str, body: Send, request: Request):
    """Reply, reply to all or forward, from the mailbox: the owner's click, never an agent's."""
    _owner(request)
    try:
        return mail.send(wid, ck, body.do, body.to, body.cc, body.text)
    except KeyError:
        raise HTTPException(404, "no such conversation") from None


class Out(BaseModel):
    note: str = ""  # the owner's comment: what they want the rule to do
    earlier: dict | None = None  # the proposal they ask to refine


class Keep(BaseModel):
    rule: dict
    note: str = ""


def _zero(wid: str) -> None:
    if wid != "zero":
        raise HTTPException(400, "mail is filtered out in Zero only")


@router.post("/api/ws/{wid}/mail/{ck}/out")
def mail_out(wid: str, ck: str, body: Out, request: Request):
    """A step proposes the OUT filter for this conversation, tested, with what else it would hide."""
    _owner(request)
    _zero(wid)
    return mail.filter_out(ck, body.note, body.earlier)


@router.post("/api/ws/{wid}/mail/{ck}/out/keep")
def mail_keep_out(wid: str, ck: str, body: Keep, request: Request):
    """The owner keeps the proposed OUT filter."""
    _owner(request)
    _zero(wid)
    return mail.keep_out(ck, body.rule, body.note)


@router.post("/api/ws/{wid}/mail/{ck}/archive")
def mail_archive(wid: str, ck: str, request: Request, back: bool = False):
    """Archive a conversation here and on its mailbox; `back` returns it to both inboxes."""
    _owner(request)
    return mail.archive(wid, ck, back)


@router.post("/api/ws/{wid}/mail/{ck}/read")
def mail_read(wid: str, ck: str, request: Request, unread: bool = False):
    """Mark a conversation read, or (`unread`) its last message unread, here and on its mailbox."""
    _owner(request)
    return mail.mark(wid, ck, not unread)


@router.post("/api/ws/{wid}/mail/{ck}/draft")
def mail_draft(wid: str, ck: str, body: Draft, request: Request):
    """The draft of a reply in a LinkedIn conversation. An agent may write one for the owner; only the owner sends."""
    by = "agent" if getattr(request.state, "agent", None) else "you"
    return mail.draft(wid, ck, body.text, by)
