"""The stream a page listens on to know what changed (pulse.py)."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from .. import pulse

router = APIRouter()


@router.get("/api/events")
async def events(request: Request):
    """Server-sent events: one line of JSON per burst of changes. For the owner's pages, not for agents."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "the pulse is for the owner's pages")

    async def stream():
        yield "retry: 2000\n\n"  # after a restart the page comes back within two seconds
        async for ev in pulse.listen():
            yield f"data: {json.dumps(ev)}\n\n" if ev else ": beat\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
