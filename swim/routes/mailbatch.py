"""Mail triaged from the list (mailbatch.py) and the Snoozed view (mailsnooze.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import mail, mailbatch, mailprio, mailsnooze
from .common import fast

router = APIRouter()


class Batch(BaseModel):
    keys: list[str]
    do: str  # archive, unarchive, read, unread, snooze, unsnooze or move
    until: str = ""  # snooze: the time it comes back, ISO with an offset
    panel: str = ""  # move: the panel it goes to


@router.post("/api/ws/{wid}/mail/batch")
def mail_batch(wid: str, body: Batch, request: Request):
    """One thing done to many conversations, one call per account. The owner's click only: an agent is refused."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sorts mail")
    try:
        return mailbatch.run(wid, body.keys, body.do, body.until, body.panel)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


def snoozed(wid: str, panels: dict, status: dict) -> dict:
    """The Snoozed view, in the shape of an Inbox panel (routes/mail.py asks it for `panel=snoozed`): the soonest back first."""
    rows = mailsnooze.lay(wid, mail._sorted(wid)[2])[1]
    items = mailprio.sorted_(wid)
    return fast({"conversations": [{**r, "panel": "snoozed", "home": mailprio.panel_of(r, items)[0], "prio": "", "attn": "",
                                    "focus": "", "draft": ""} for r in rows],
                 "panels": panels, "panel": "snoozed", "more": 0, **status})


def count(wid: str) -> dict:
    """The Snoozed tab's count, beside the panels' (only when something is snoozed)."""
    n = len(mailsnooze.lay(wid, mail._sorted(wid)[2])[1]) if mailsnooze.entries(wid) else 0
    return {"snoozed": {"count": n, "unread": 0}} if n else {}
