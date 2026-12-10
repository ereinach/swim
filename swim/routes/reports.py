"""Reports to Swim's GitHub (reports.py): the card's state, the owner's token, issues alike, and the owner's Send.
Every route is the owner's: an agent writes a report block, it never sends one nor reads the token."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import habits, reports, store
from .threads import _send, full

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sends a report")


class Token(BaseModel):
    token: str


class Go(BaseModel):
    message: int
    item: int = 0
    do: Literal["send", "add", "dismiss", "fix"]
    number: int = 0  # the issue a comment goes on (`add`)
    fields: dict[str, str] = {}


@router.get("/api/reports")
def report_status(request: Request):
    _owner(request)
    return reports.status()


@router.post("/api/reports/token")
def report_token(body: Token, request: Request):
    _owner(request)
    try:
        return reports.set_token(body.token)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.get("/api/reports/similar")
def report_similar(title: str, request: Request):
    _owner(request)
    try:
        return reports.similar(title)
    except reports.Refused as exc:
        raise HTTPException(502, str(exc)) from None


@router.post("/api/ws/{wid}/threads/{tid}/reports")
def report_go(wid: str, tid: str, body: Go, request: Request):
    _owner(request)
    if body.do == "fix":  # a thread in Swim's own workspace takes the fix on, at once
        try:
            t = reports.fix(wid, tid, body.message, body.item, body.fields)
        except KeyError:
            raise HTTPException(404, "no such report") from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        habits.happened(t["workspace"], "thread.started", t["title"], t["id"])
        _send(t["workspace"], t, [])
        return full(store.get_thread(wid, tid))
    try:
        return full(reports.go(wid, tid, body.message, body.item, body.do, body.fields, body.number))
    except KeyError:
        raise HTTPException(404, "no such report") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except reports.Refused as exc:
        raise HTTPException(502, str(exc)) from None
