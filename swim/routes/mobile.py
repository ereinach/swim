"""The mobile web app (`swim/web/m/`): its page, and the one read it starts from, every workspace's threads at once."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from .. import focus, records, settings, store, usage
from .common import WEB, fast
from .threads import summary

router = APIRouter()


@router.get("/m")
@router.get("/m/")
def page():
    """The phone's page. Its routes are in the hash, so this is the only address it needs."""
    return FileResponse(WEB / "m" / "index.html")


@router.get("/api/mobile")
def overview(request: Request):
    """What the phone's lists are made of, in one call rather than one per workspace: the workspaces, and their
    threads not archived, newest first, each saying which workspace it is in. Lighter than /api/state: no git, no mail.
    For the owner's page only: it reads every workspace, which an agent may not."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "the phone's lists are for the owner")
    spaces, rows = [], []
    for ws in store.workspaces():
        wid = ws["id"]
        spaces.append({"id": wid, "num": ws["num"], "name": ws["name"], "colour": ws.get("colour"), "agent_name": store.agent_name(wid)})
        try:
            plans, focused = records.plans(wid), focus.picked(wid)
        except Exception:  # a workspace that cannot be read whole still lists its threads
            plans, focused = {}, {}
        rows += [{**summary(t, plans, None, focused), "workspace": wid}
                 for t in store.thread_heads(wid) if not t["archived"] and not t.get("quick")]
    rows.sort(key=lambda t: t["updated"], reverse=True)
    return fast({"workspaces": spaces, "threads": rows, "models": settings.model_sources(), "usage": usage.usage()})
