"""Bookmarks: the owner's pages kept in a workspace's knowledge base (bookmarks.py). The owner's click only."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import bookmarks, files, store

router = APIRouter()


class Bookmark(BaseModel):
    url: str = ""
    file: str = ""   # or a file opened from a link (files.py), its path; `tid` the thread it was opened in
    tid: str = ""
    title: str = ""
    note: str = ""


@router.get("/api/ws/{wid}/bookmarks")
def listed(wid: str):
    store.workspace(wid)
    return bookmarks.all(wid)


@router.post("/api/ws/{wid}/bookmarks")
def save(wid: str, body: Bookmark, request: Request):
    """The bookmark icon of a projector tab: the address saved (the browser's page, where the owner is now), or a file's
    pointer; or its bookmark brought up to date."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner bookmarks from the projector; an agent writes the file itself")
    store.workspace(wid)
    url, title = body.url, body.title
    if body.file:
        try:
            p, _ = files.resolve(wid, body.tid, body.file)
        except KeyError:
            raise HTTPException(404, "there is no such file") from None
        url, title = bookmarks.pointer(wid, p), title or p.name
    return {"name": bookmarks.save(wid, url, title, body.note)}
