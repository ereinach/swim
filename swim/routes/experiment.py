"""Experiments and races (experiment.py, race.py): the owner's clicks on their cards. Every write is the owner's only:
an agent cannot start its own loop, judge it, or pick the winner of a race it runs in."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import experiment, race, store
from .common import PORT
from .threads import full

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "the owner's click only")


class Measure(BaseModel):
    cmd: str = ""
    better: str = "lower"
    timeout: int = experiment.TIMEOUT
    pattern: str = ""


class Pick(BaseModel):
    thread: str


@router.post("/api/ws/{wid}/threads/{tid}/experiment/start")
def start(wid: str, tid: str, body: Measure, request: Request):
    """Start the loop from the measure on the card, as the owner edited it: the baseline first, then the first turn."""
    _owner(request)
    cfg = {"cmd": body.cmd.strip(), "better": "higher" if body.better == "higher" else "lower", "timeout": body.timeout,
           "pattern": body.pattern.strip()}
    if not cfg["cmd"]:
        raise ValueError("a measuring command is needed")
    store.update_thread(wid, tid, needs_you=False, why="")
    return full(experiment.start(wid, tid, PORT, cfg))


@router.post("/api/ws/{wid}/threads/{tid}/experiment/stop")
def stop(wid: str, tid: str, request: Request):
    _owner(request)
    return full(experiment.stop(wid, tid))


@router.post("/api/ws/{wid}/threads/{tid}/experiment/resume")
def resume(wid: str, tid: str, request: Request):
    _owner(request)
    store.update_thread(wid, tid, needs_you=False, why="")
    return full(experiment.resume(wid, tid, PORT))


@router.get("/api/ws/{wid}/threads/{tid}/race")
def standing(wid: str, tid: str):
    """How each entrant goes, worked out now."""
    return race.standing(wid, tid)


@router.post("/api/ws/{wid}/threads/{tid}/race/go")
def go(wid: str, tid: str, request: Request):
    _owner(request)
    return full(race.go(wid, tid, PORT))


@router.post("/api/ws/{wid}/threads/{tid}/race/drop")
def drop(wid: str, tid: str, request: Request):
    _owner(request)
    return full(race.drop(wid, tid))


@router.post("/api/ws/{wid}/threads/{tid}/race/pick")
def pick(wid: str, tid: str, body: Pick, request: Request):
    _owner(request)
    return full(race.pick(wid, tid, body.thread))
