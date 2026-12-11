"""The solicitation policy (solicit.py): a workspace's lines, and in Zero each mailbox's switch, the questions and the
log. Reading is open to the workspace's agent; every change is the owner's: the policy acts on their mailbox."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import records, solicit

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner changes the solicitation policy")


def _zero(wid: str) -> None:
    if wid != "zero":
        raise HTTPException(404, "the policy's mailboxes, questions and log are Zero's")


@router.get("/api/ws/{wid}/solicit")
def solicit_get(wid: str):
    try:
        tasks = [{"id": r["id"], "title": r["fields"]["title"]} for r in records.find(wid, "task")
                 if r["fields"].get("status") != "done" and not r["fields"].get("plan")]
        out = {"lines": solicit.lines(wid), "tasks": tasks}
    except KeyError:
        raise HTTPException(404, "no such workspace") from None
    return {**out, **(solicit.view() if wid == "zero" else {})}


class Lines(BaseModel):
    lines: list[dict]


@router.put("/api/ws/{wid}/solicit/lines")
def solicit_lines(wid: str, body: Lines, request: Request):
    _owner(request)
    try:
        return {"lines": solicit.set_lines(wid, body.lines)}
    except KeyError:
        raise HTTPException(404, "no such workspace") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


class Turn(BaseModel):
    account: str
    on: bool


@router.post("/api/ws/{wid}/solicit/accounts")
def solicit_turn(wid: str, body: Turn, request: Request):
    _owner(request)
    _zero(wid)
    try:
        return solicit.turn(body.account, body.on)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


class Answer(BaseModel):
    address: str
    solicitation: bool


@router.post("/api/ws/{wid}/solicit/answer")
def solicit_answer(wid: str, body: Answer, request: Request):
    _owner(request)
    _zero(wid)
    try:
        return solicit.answer(body.address, body.solicitation)
    except KeyError:
        raise HTTPException(404, "no such question") from None


class Do(BaseModel):
    do: Literal["undo", "keep"]


@router.post("/api/ws/{wid}/solicit/log/{lid}")
def solicit_log(wid: str, lid: str, body: Do, request: Request):
    _owner(request)
    _zero(wid)
    try:
        return solicit.undo(lid) if body.do == "undo" else solicit.keep(lid)
    except KeyError:
        raise HTTPException(404, "no such line in the log") from None
