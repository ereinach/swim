"""The briefing (briefing.py): what is going on in every workspace, in one call. Zero's agent reads it to answer
"what happened today?"; any other agent gets its own workspace only."""
from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse

from .. import briefing
from .common import fast

router = APIRouter()


@router.get("/api/briefing")
def get_briefing(request: Request, since: str = "", ws: str = "", days: int = briefing.DAYS, format: str = "json"):
    """`since`: a day, a moment or a span back (24h, 3d); the start of today by default. `ws`: workspace ids, comma
    separated, all by default. `days`: how far ahead tasks and events are looked for. `format=text`: short markdown."""
    wids = [w for w in ws.split(",") if w.strip()] or None
    home = getattr(request.state, "agent", None)
    if home and home != "zero":  # an agent reaches its own workspace only (server._compartment)
        wids = [home]
    b = briefing.briefing(briefing.since_of(since), wids, days=max(0, min(days, 90)))
    return PlainTextResponse(briefing.text(b)) if format == "text" else fast(b)
