"""Mail in the Inbox."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from .. import focus, h2h, mail, mailfolders, mailprio, mailsearch, mailsnooze, office, store
from . import mailbatch
from .common import fast

router = APIRouter()

# The workspace's mailboxes in its Inbox (mail.py). Deciding on mail is the owner's: an agent is refused.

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


_PLACED: dict[tuple, tuple] = {}  # (workspace, archived) -> (what it was made from, each row's marks, the panels' counts)


def _placed(wid: str, archived: bool, focused: dict) -> tuple[list[dict], list[tuple], dict]:
    """The Inbox's rows (shared, never to be changed), each one's marks (its panel, why, and whether someone waits),
    and each panel's count and unread. Zero's Inbox is thousands of conversations: placing them took most of a second
    at every visit and refresh, so the marks are kept while the rows (the same list while the Inbox is not made again),
    the sort, the focus and the owner's addresses stay the same; the marks alone, not a copy of every row."""
    made, items, own = mail._made(wid, archived)[2], mailprio.sorted_(wid), mail.mine()
    hit = _PLACED.get((wid, archived))
    if hit and hit[0][0] is made and hit[0][1:] == (items, focused, own):
        return made, hit[1], hit[2]
    panels: dict[str, dict] = {c: {"count": 0, "unread": 0} for c in mailprio.CATS}  # each panel's count and unread, for its tab
    marks = []
    for r in made:  # the panel Zero sorted it in (mailprio.py); not sorted yet, or too old to be: Other
        panel, why = mailprio.panel_of(r, items)
        attn = "" if archived else mailprio.attention({**r, "panel": panel}, r["key"] in focused, own)  # someone waiting, or an alert
        if not archived and (r.get("snoozed") or {}).get("back") == "time":  # back from snooze: the owner asked to see it now
            attn = "you"
        marks.append((panel, why, attn))
        p = panels.setdefault(panel, {"count": 0, "unread": 0})
        p["count"] += 1
        p["unread"] += r["unread"]
    _PLACED[(wid, archived)] = ((made, items, focused, own), marks, panels)
    return made, marks, panels


@router.get("/api/ws/{wid}/mail")
def mail_inbox(wid: str, archived: bool = False, panel: str = "", limit: int = -1, q: str = ""):
    """The Inbox's conversations, newest first, with each panel's counts and the mail's status. Its panels are Zero's
    sort by priority (mailprio.py), and Other. `panel` gives only the one on screen (the first takes the ones in focus
    too; one that is gone gives the first), `limit` only that many of
    them (0: the status alone), and `more` says how many are left out: Zero's mail is thousands of conversations,
    megabytes the page asked for and drew at each refresh. `q` searches every panel instead."""
    focused = focus.picked(wid)
    made, marks, panels = _placed(wid, archived, focused)
    if not archived:  # the Snoozed view, a tab beside the panels (mailsnooze.py)
        panels = {**panels, **mailbatch.count(wid)}
        if panel == "snoozed" and "snoozed" in panels and not q.strip():
            return mailbatch.snoozed(wid, {k: dict(v) for k, v in panels.items()}, mail.status(wid))
    rows, said = list(zip(made, marks)), None
    if q.strip():  # a search looks in every panel, bodies and a few operators too (mailsearch.py)
        hits, said = mailsearch.local(wid, q, made, archived)
        rows = [(r, m) for r, m in rows if r["key"] in hits]
        panel = ""
    elif panel:
        first = mailprio.CATS[0]  # the first panel shows the threads, and from every panel the mail in focus, the people waiting and the alerts
        panel = panel if panel in panels else first
        rows = [(r, m) for r, m in rows if m[0] == panel or (panel == first and (r["key"] in focused or m[2]))]
    shown = rows if limit < 0 else rows[:limit]
    drafts = {x["conv"]: x["thread"] for x in h2h.ready(wid)}  # the replies prepared and waiting, each in its thread
    return fast({"conversations": [{**r, "panel": m[0], "prio": m[1], "attn": m[2], "focus": focused.get(r["key"], ""),
                                    "draft": drafts.get(r["key"], "")} for r, m in shown], "panels": {k: dict(v) for k, v in panels.items()},
                 "panel": panel, "more": len(rows) - len(shown), **({"search": said} if said else {}), **mail.status(wid)})


class Remote(BaseModel):
    q: str
    more: dict | None = None  # account -> the token of its next page


@router.post("/api/ws/{wid}/mail/search")
def mail_search(wid: str, body: Remote, request: Request):
    """The query as typed to each mailbox's own search (Gmail's, Outlook's), one page each: only on the owner's Enter
    or click, never as they type. Each call is one call per mailbox, kept five minutes (mailsearch.py)."""
    _owner(request)
    return fast(mailsearch.remote(wid, body.q, body.more))


@router.post("/api/ws/{wid}/mail/check")
def mail_check(wid: str, request: Request):
    """Fetch now."""
    _owner(request)
    return {"started": mail.run(wid), **mail.status(wid)}


class Lessons(BaseModel):
    lessons: list[str]


@router.put("/api/ws/{wid}/mail/lessons")
def mail_lessons(wid: str, body: Lessons, request: Request):
    _owner(request)
    return mail.set_lessons(wid, body.lessons)


@router.get("/api/ws/{wid}/mail/find")
def mail_find(wid: str, id: str, request: Request):
    """The conversation a mailbox's own id names (the end of a Gmail address): in this workspace's mail first, then,
    for the owner, in another workspace's. 404 when Swim does not hold it, and the link goes to the mailbox."""
    order = [wid] + ([] if getattr(request.state, "agent", None) else
                     [w["id"] for w in store.workspaces() if w["id"] != wid])
    for w in order:
        ck = mail.find(w, id)
        if ck:
            return {"workspace": w, "key": ck}
    got = None if getattr(request.state, "agent", None) else mailsearch.lookup(wid, id)  # older: asked of the mailbox
    if got:
        return got
    raise HTTPException(404, "Swim does not hold that conversation")


@router.get("/api/ws/{wid}/mail/message/{mk}")
def mail_message(wid: str, mk: str):
    """One message whole, with its HTML."""
    return mail.message(wid, mk)


@router.get("/api/ws/{wid}/mail/file/{mk}/{n}")
def mail_file(wid: str, mk: str, n: int):
    """An image a message shows inline (`cid:`), fetched from the mailbox once."""
    data, kind = mail.file(wid, mk, n)
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/api/ws/{wid}/mail/attachment/{mk}/{n}")
def mail_attachment(wid: str, mk: str, n: int, view: bool = False):
    """A file attached to a message, fetched from the mailbox once, for its preview and the projector. Sandboxed as a
    projection is (threads.projection): a page in a mail runs nothing in Swim's origin; a PDF reader needs none.
    `view`: a spreadsheet or a Word document, read as data (office.py)."""
    try:
        path, kind, name = mail.attachment(wid, mk, n)
    except KeyError:
        raise HTTPException(404, "no such attachment") from None
    if view:
        return office.view(path)
    pdf = kind == "application/pdf" or path.suffix == ".pdf"
    return Response(path.read_bytes(), media_type=kind, headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}", "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=86400", **({} if pdf else {"Content-Security-Policy": "sandbox"})})


@router.get("/api/ws/{wid}/mail/{ck}")
def mail_conversation(wid: str, ck: str, request: Request):
    """A conversation. The owner opening it marks it read, here and on its mailbox; an agent reading it does not."""
    owner = not getattr(request.state, "agent", None)
    c = mail.conversation(wid, ck, read=owner, whole=True)
    if c.get("found"):  # found by the mailbox's search, not held: sorted in no panel
        return {**c, "prio": None}
    if owner and c["messages"]:
        mailsnooze.seen(wid, ck, max(m["date"] for m in c["messages"]))  # back from snooze, and now opened: done
    x = mailprio.sorted_(wid).get(ck)
    return {**c, "snooze": mailsnooze.of(wid, ck), "prio": {"panels": mailprio.CATS, "cat": x["cat"] if x else mailprio.OTHER, "why": x.get("why", "") if x else "", "by": x.get("by", "") if x else ""}}


class Move(BaseModel):
    panel: str
    text: str = ""  # the owner's words: why it goes there


@router.post("/api/ws/{wid}/mail/{ck}/prio")
def mail_prio(wid: str, ck: str, body: Move, request: Request):
    """The owner moves a conversation to another panel: kept, and a lesson for Zero's next sort (mailprio.py)."""
    _owner(request)
    try:
        return mailprio.move(wid, ck, body.panel, body.text)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except KeyError:
        raise HTTPException(404, "no such conversation") from None


@router.post("/api/ws/{wid}/mail/{ck}/send")
def mail_send(wid: str, ck: str, body: Send, request: Request):
    """Reply, reply to all or forward, from the mailbox: the owner's click, never an agent's."""
    _owner(request)
    mailfolders.forget()  # Sent and Drafts are asked again
    try:
        return mail.send(wid, ck, body.do, body.to, body.cc, body.text)
    except KeyError:
        raise HTTPException(404, "no such conversation") from None


class Redraft(BaseModel):
    mk: str = ""  # the draft's message, when it is one of the conversation
    did: str = ""  # the draft's id, once a save answered it
    to: list[str] = []
    cc: list[str] = []
    text: str = ""
    send: bool = False


@router.post("/api/ws/{wid}/mail/{ck}/redraft")
def mail_redraft(wid: str, ck: str, body: Redraft, request: Request):
    """A reply kept in the mailbox's drafts as the owner writes it (new, or one already there), or sent from there:
    the owner's, never an agent's."""
    _owner(request)
    mailfolders.forget()
    try:
        return mail.redraft(wid, ck, body.mk, body.to, body.cc, body.text, body.send, body.did)
    except KeyError:
        raise HTTPException(404, "no such conversation") from None


class Drop(BaseModel):
    did: str


@router.post("/api/ws/{wid}/mail/{ck}/redraft/drop")
def mail_drop_draft(wid: str, ck: str, body: Drop, request: Request):
    """Discard: the draft kept for the owner deleted from the mailbox's drafts, on their click only."""
    _owner(request)
    mailfolders.forget()
    try:
        return mail.drop_draft(wid, ck, body.did)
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
    got = mail.archive(wid, ck, back)
    mailsnooze.clear(wid, [ck])
    return got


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
