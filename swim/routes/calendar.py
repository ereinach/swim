"""The Calendar panel (calendars.py): a week of a workspace's calendars, which calendars it takes, its rules' cards."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import calendars, rings

router = APIRouter()


class Mode(BaseModel):
    account: str
    calendar: str
    mode: str  # all, rules or off


class Decide(BaseModel):
    do: str  # add or dismiss
    note: str = ""


class NewEvent(BaseModel):
    account: str
    calendar: str
    title: str
    start: str  # "2026-11-26T10:00" in this computer's zone, or a day
    end: str = ""
    where: str = ""
    note: str = ""


class Change(BaseModel):
    account: str
    calendar: str
    fields: dict  # title, start, end, where, note
    notify: bool = False  # send the guests Google's update


class Zones(BaseModel):
    zones: list[str]


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner changes this")


@router.get("/api/ws/{wid}/calendar")
def calendar_week(wid: str, start: str = "", days: int = 7):
    """What the panel shows: `start` a day (a Monday when not said), for `days` days."""
    return calendars.week(wid, start, days)


@router.post("/api/ws/{wid}/calendar/refresh")
def calendar_refresh(wid: str):
    from .. import store
    return {"fetching": calendars.refresh(calendars.accounts(store.workspace(wid)), force=True)}


@router.put("/api/ws/{wid}/calendar/mode")
def calendar_mode(wid: str, body: Mode, request: Request):
    """Take a calendar whole, by rule, or not at all."""
    _owner(request)
    calendars.set_mode(wid, body.account, body.calendar, body.mode)
    return {"ok": True}


@router.post("/api/ws/{wid}/calendar/suggest")
def calendar_suggest(wid: str):
    """Ask the step for rules now, in the background."""
    calendars.later(wid)
    return {"ok": True}


@router.post("/api/ws/{wid}/calendar/cards/{cid}")
def calendar_decide(wid: str, cid: str, body: Decide, request: Request):
    _owner(request)
    return calendars.decide(wid, cid, body.do, body.note)


@router.post("/api/ws/{wid}/calendar/events")
def calendar_create(wid: str, body: NewEvent, request: Request):
    """A new event, written to Google at once. The owner's: an agent writes through its own Google tools, with approvals."""
    _owner(request)
    return calendars.create(wid, body.account, body.calendar, body.title, body.start, body.end, body.where, body.note)


@router.patch("/api/ws/{wid}/calendar/events/{eid}")
def calendar_change(wid: str, eid: str, body: Change, request: Request):
    _owner(request)
    return calendars.change(wid, body.account, body.calendar, eid, body.fields, body.notify)


@router.delete("/api/ws/{wid}/calendar/events/{eid}")
def calendar_delete(wid: str, eid: str, account: str, calendar: str, request: Request, notify: bool = False):
    _owner(request)
    return calendars.delete(wid, account, calendar, eid, notify)


@router.put("/api/calendar/zones")
def calendar_zones(body: Zones, request: Request):
    _owner(request)
    return {"zones": calendars.set_zones(body.zones)}


class Ring(BaseModel):
    at: int  # the reminder answered, in minutes before the start


@router.get("/api/rings")
def rings_due():
    """The owner's meetings ringing now, in every workspace."""
    return rings.due()


@router.post("/api/rings/{rid:path}")
def rings_answer(rid: str, body: Ring, request: Request):
    _owner(request)
    return rings.answer(rid, body.at)
