"""The history of the knowledge base and the principles (kbhistory.py): read by anyone of the workspace, undone by the owner."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import kbhistory, store

router = APIRouter()


class Undo(BaseModel):
    of: str
    sha: str


@router.get("/api/ws/{wid}/kb-history")
def history(wid: str, of: str = "knowledge", sha: str = ""):
    """The changes to `of` ("principles", "knowledge", "knowledge/<file>"), or one of them as a diff with `sha`."""
    store.workspace(wid)
    try:
        return kbhistory.change(wid, of, sha) if sha else {"of": of, "changes": kbhistory.history(wid, of)}
    except KeyError:
        raise HTTPException(404, "no such change")


@router.post("/api/ws/{wid}/kb-history/undo")
def undo(wid: str, body: Undo, request: Request):
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner undoes a change to the knowledge base or the principles")
    store.workspace(wid)
    try:
        return kbhistory.undo(wid, body.of, body.sha)
    except KeyError:
        raise HTTPException(404, "no such change")
