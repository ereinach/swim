"""Pull requests to Swim's public repository (contribute.py): the card's state, and the owner's Open pull request.
Every route is the owner's: an agent writes a contribute block, it never sends one nor reads the token (which is the
reports' one, saved with `POST /api/reports/token`)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import contribute, reports
from .threads import full

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sends a pull request")


class Go(BaseModel):
    message: int
    do: Literal["open", "dismiss"]
    fields: dict[str, str] = {}


@router.get("/api/ws/{wid}/threads/{tid}/contribute")
def contribute_state(wid: str, tid: str, request: Request):
    _owner(request)
    try:
        return contribute.state(wid, tid)
    except KeyError:
        raise HTTPException(404, "no such thread") from None


@router.post("/api/ws/{wid}/threads/{tid}/contribute")
def contribute_go(wid: str, tid: str, body: Go, request: Request):
    _owner(request)
    try:
        return full(contribute.go(wid, tid, body.message, body.do, body.fields))
    except KeyError:
        raise HTTPException(404, "no such contribution") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except (reports.Refused, contribute.Refused) as exc:
        raise HTTPException(502 if isinstance(exc, reports.Refused) else 409, str(exc)) from None
