"""H2H: the replies Swim prepared by itself and that wait for the owner (h2h.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from .. import h2h

router = APIRouter()


@router.get("/api/h2h/ready")
def h2h_ready(request: Request):
    """Every workspace's replies ready and not sent yet, newest first, for the page's notification. The owner's only."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner is told")
    return {"ready": h2h.ready(), "levels": list(h2h.LEVELS), "built": list(h2h.BUILT)}
