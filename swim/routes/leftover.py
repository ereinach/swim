"""Left running (leftover.py): what threads' agents started and left behind, listed for the owner and stopped on their click."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from .. import leftover

router = APIRouter()


@router.get("/api/ws/{wid}/leftovers")
def leftovers(wid: str):
    """What this workspace's threads left running; from Zero, every workspace's."""
    return {"left": leftover.left(None if wid == "zero" else wid)}


@router.post("/api/ws/{wid}/leftovers/{pid}/stop")
def leftover_stop(wid: str, pid: int, request: Request):
    """Stop one, and all it started. The owner's only: an agent stops its own with `kill`, and is told of them."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner stops what is listed here")
    try:
        return leftover.stop(None if wid == "zero" else wid, pid)
    except KeyError:
        raise HTTPException(404, "that process is not listed: it ended, or it is not one a thread left running")
