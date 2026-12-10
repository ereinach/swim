"""Records, a workspace's typed data, and the owner's alerts."""
from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from .. import agent, clock, records, series

router = APIRouter()

# A workspace's typed data. Every write goes through the gate in records.py, which answers 400 with
# the reason when it refuses one.

class RecordWrite(BaseModel):
    fields: dict
    by: str = "you"
    scope: str | None = None  # for an event that repeats: this, following or all (series.py)
    occurrence: str | None = None  # the date of the series it is about, for this and following


def _caller(request: Request, wid: str, write: bool, by: str) -> str:
    """Who writes: an agent under its own name, whatever it says; anyone else as they say.
    Whether the agent may be in this workspace was settled at the door (_compartment)."""
    return agent.AGENT if getattr(request.state, "agent", None) else by


@router.get("/api/records/types")
def record_types():
    return records.types()


@router.get("/api/ws/{wid}/records/{kind}")
def list_records(wid: str, kind: str, request: Request):
    _caller(request, wid, False, "")
    return records.find(wid, kind)


@router.post("/api/ws/{wid}/records/{kind}")
def add_record(wid: str, kind: str, body: RecordWrite, request: Request):
    return records.create(wid, kind, body.fields, _caller(request, wid, True, body.by))


@router.get("/api/ws/{wid}/records/{kind}/{rid}")
def get_record(wid: str, kind: str, rid: str, request: Request):
    _caller(request, wid, False, "")
    return records.get(wid, kind, rid)


@router.patch("/api/ws/{wid}/records/{kind}/{rid}")
def patch_record(wid: str, kind: str, rid: str, body: RecordWrite, request: Request):
    if kind == "event":  # a series asks which dates
        return series.edit(wid, rid, body.fields, body.scope, body.occurrence, _caller(request, wid, True, body.by))
    return records.update(wid, kind, rid, body.fields, _caller(request, wid, True, body.by))


@router.delete("/api/ws/{wid}/records/{kind}/{rid}")
def remove_record(wid: str, kind: str, rid: str, request: Request, by: str = "you",
                  scope: str | None = None, occurrence: str | None = None):
    if kind == "event":
        series.remove(wid, rid, scope, occurrence, _caller(request, wid, True, by))
    else:
        records.remove(wid, kind, rid, _caller(request, wid, True, by))
    return {"ok": True}


class AlertAnswer(BaseModel):
    do: str  # seen, snooze or done
    minutes: int = 10


@router.get("/api/alerts")
def owner_alerts():
    """The owner's events that came due and wait for an answer, in every workspace."""
    return clock.alerts()


@router.post("/api/ws/{wid}/alerts/{rid}")
def answer_alert(wid: str, rid: str, body: AlertAnswer):
    """The owner dismissed an alert, snoozed it or marked its event done."""
    return clock.answer(wid, rid, body.do, body.minutes)
