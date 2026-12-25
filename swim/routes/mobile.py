"""The mobile web app (`swim/web/m/`): its page, and the one read it starts from, every workspace's threads at once."""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from .. import focus, pulse, records, settings, store, usage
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
    spaces, rows, now = [], [], time.monotonic()
    for ws in store.workspaces():
        wid = ws["id"]
        spaces.append({"id": wid, "num": ws["num"], "name": ws["name"], "colour": ws.get("colour"), "agent_name": store.agent_name(wid)})
        mark, kept = pulse.mark(wid), _kept.get(wid)
        if not (kept and kept[0] == mark and now - kept[1] < KEPT):
            kept = _kept[wid] = (mark, now, _rows(wid))
        rows += kept[2]
    rows = [{**r, "activity": live.get((r["workspace"], r["id"]), r["activity"])} for r in rows] if (live := _said()) else rows
    rows.sort(key=lambda t: t["updated"], reverse=True)
    return fast({"workspaces": spaces, "threads": rows, "models": settings.model_sources(), "usage": usage.usage()})


KEPT = 60.0  # seconds a workspace's rows are given again while nothing was announced there (as /api/state's parts)
_kept: dict[str, tuple[tuple, float, list]] = {}  # workspace -> (pulse.mark, when they were made, its rows)


def _rows(wid: str) -> list[dict]:
    """One workspace's threads as the phone lists them. Made again only when the pulse names the workspace: an agent at
    work in one project no longer makes every workspace's list again at each word it writes."""
    try:
        plans, focused = records.plans(wid), focus.picked(wid)
    except Exception:  # a workspace that cannot be read whole still lists its threads
        plans, focused = {}, {}
    return [{**summary(t, plans, None, focused), "workspace": wid}
            for t in store.thread_heads(wid) if not t["archived"] and not t.get("quick") and not t.get("hidden")]


def _said() -> dict:
    """What each running turn says it is doing now (store.live): the rows kept show it."""
    return {k: v["activity"] for k, v in store.said().items() if "activity" in v}
