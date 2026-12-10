"""Calls: a recorded call's thread in Zero (calls.py). The owner, or Zero's Main on their word, settles a word
the transcription could not."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import callroutes, calls
from .common import PORT

router = APIRouter()


class Fix(BaseModel):
    guess: str
    said: str  # "" keeps the guess
    turn: int | None = None


@router.post("/api/calls/{tid}/fix")
def fix_word(tid: str, body: Fix, request: Request):
    if getattr(request.state, "agent", "zero") != "zero":
        raise HTTPException(403, "only Zero's agent settles a call's words")
    return calls.fix(tid, body.guess, body.said, body.turn)


class Verdict(BaseModel):
    to: list[str]  # workspace ids, or ["zero"]: it stays in Zero


@router.post("/api/calls/{tid}/route")
def sort_call(tid: str, body: Verdict, request: Request):
    """The owner says where a call belongs (Right, or Fix): kept as an example, and a route proposed from it."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sorts a call")
    return callroutes.verdict(tid, body.to, PORT)


class RouteAnswer(BaseModel):
    do: str  # add, skip, edit (with `rule`), revise (with `asked`)
    rule: dict | None = None
    asked: str = ""


@router.post("/api/calls/{tid}/proposal")
def answer_route(tid: str, body: RouteAnswer, request: Request):
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner adds a route")
    if body.do == "edit":
        return callroutes.edit(tid, body.rule or {})
    if body.do == "revise":
        return callroutes.revise(tid, body.asked)
    return callroutes.decide(tid, body.do)


@router.post("/api/calls/routes/check")
def check_route(body: dict, request: Request):
    """A route as the owner is editing it, tried on the calls they sorted (callroutes.check)."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner edits a route")
    return callroutes.check(body)
