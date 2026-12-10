"""Bookmarks: the owner's pages kept in a workspace's knowledge base (bookmarks.py). The owner's click only."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import bookmarks, store

router = APIRouter()


class Bookmark(BaseModel):
    url: str
    title: str = ""
    note: str = ""


@router.get("/api/ws/{wid}/bookmarks")
def listed(wid: str):
    store.workspace(wid)
    return bookmarks.all(wid)


@router.post("/api/ws/{wid}/bookmarks")
def save(wid: str, body: Bookmark, request: Request):
    """The projector's Bookmark button: the address saved, or its bookmark brought up to date."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner bookmarks from the projector; an agent writes the file itself")
    store.workspace(wid)
    return {"name": bookmarks.save(wid, body.url, body.title, body.note)}
