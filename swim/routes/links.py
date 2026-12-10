"""Links: what a thing links to and what links to it, one hop (links.py), for an agent following a trail and for the
pages' "Linked to" and "Mentioned in"."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import links, store

router = APIRouter()


@router.get("/api/ws/{wid}/links")
def lookup(wid: str, of: str, rel: str = "", dir: str = "", limit: int = 20):
    store.workspace(wid)
    if rel and rel not in links.RELS:
        raise HTTPException(400, f"rel: one of {', '.join(links.RELS)}")
    if dir and dir not in ("in", "out"):
        raise HTTPException(400, "dir: in or out")
    try:
        return links.lookup(wid, of, rel, dir, limit)
    except links.Unknown as exc:
        raise HTTPException(404, str(exc))


@router.get("/api/links/rels")
def rels():
    """The types of links, each with its name from the other end, and the ones written by hand."""
    return {"rels": links.RELS, "writable": list(links.WRITABLE)}
