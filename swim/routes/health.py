"""The connections a service refuses, for the line above a workspace's pages (health.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from .. import health

router = APIRouter()


@router.get("/api/ws/{wid}/health")
def health_problems(wid: str):
    return {"problems": health.problems(wid)}


@router.post("/api/ws/{wid}/health/memory/seen")
def health_memory_seen(wid: str, request: Request):
    """The owner dismisses what the server's memory watch found; never an agent."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner dismisses this")
    health.memory_seen()
    return {"problems": health.problems(wid)}
