"""Sources: the passage a pointer leads to (sources.py), for an agent that checks before it answers, and for
the page, which shows it when the owner clicks a pointer."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import sources, store

router = APIRouter()


@router.get("/api/ws/{wid}/source")
def source(wid: str, ref: str):
    store.workspace(wid)
    try:
        return sources.read(wid, ref)
    except sources.Unknown as exc:
        raise HTTPException(404, str(exc))


@router.get("/api/ws/{wid}/sources/broken")
def broken(wid: str):
    """The pointers of the knowledge base that lead nowhere."""
    store.workspace(wid)
    return [{"page": p, "ref": r, "why": w} for p, r, w in sources.broken(wid)]
