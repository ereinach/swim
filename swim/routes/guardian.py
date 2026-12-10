"""The guardian: it watches the owner's time on a workspace (guardian.py), and the slug a workspace is renamed to
(rename.py). Both are the owner's: an agent is refused."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import guardian, rename, store

router = APIRouter()


class Snooze(BaseModel):
    minutes: int
    leave_when: str


class Slug(BaseModel):
    slug: str  # "" cancels a rename that waits


def _owner(request: Request, why: str) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, why)


@router.get("/api/ws/{wid}/guardian")
def guardian_check(wid: str):
    store.workspace(wid)
    return {"guardian": guardian.check(wid)}


@router.post("/api/ws/{wid}/guardian/snooze")
def guardian_snooze(wid: str, body: Snooze, request: Request):
    _owner(request, "only the owner answers the guardian")
    return guardian.snooze(wid, body.minutes, body.leave_when)


@router.post("/api/ws/{wid}/guardian/stop")
def guardian_stop(wid: str, request: Request):
    _owner(request, "only the owner answers the guardian")
    return guardian.stop(wid)


@router.put("/api/ws/{wid}/slug")
def new_slug(wid: str, body: Slug, request: Request):
    """Queue a new slug for the workspace, applied when Swim restarts (rename.py)."""
    _owner(request, "only the owner renames a workspace")
    return {"rename": rename.ask(wid, body.slug)}
