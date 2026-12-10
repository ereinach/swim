"""The owner's click on an event or a person card of a reply (cards.py)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import actions, cards
from .threads import full

router = APIRouter()


class Apply(BaseModel):
    message: int
    kind: Literal["event", "person"]
    item: int = 0
    do: Literal["add", "link", "new"] = "add"
    person: str = ""  # the one in People, to link
    fields: dict[str, str] = {}


@router.post("/api/ws/{wid}/threads/{tid}/cards")
def card_apply(wid: str, tid: str, body: Apply, request: Request):
    """Put an event on the calendar, or a person in People, as the owner edited it: their click, never an agent's."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner applies a card")
    try:
        return full(cards.apply(wid, tid, body.message, body.kind, body.item, body.do, body.fields, body.person))
    except actions.Refused as exc:
        raise HTTPException(400, str(exc)) from None
