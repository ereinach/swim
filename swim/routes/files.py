"""Files a conversation names: which ones lead somewhere, a folder's entries, a file read and saved (files.py)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import files

router = APIRouter()


class Which(BaseModel):
    thread: str = ""
    paths: list[str] = []


class Save(BaseModel):
    path: str
    text: str
    stamp: int | None = None


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner opens files here: an agent reads and edits them itself")


def _found(fn, *args):
    try:
        return fn(*args)
    except KeyError:
        raise HTTPException(404, "There is no such file or folder here.")


@router.post("/api/ws/{wid}/files/which")
def which(wid: str, body: Which, request: Request):
    _owner(request)
    return files.which(wid, body.thread, body.paths)


@router.get("/api/ws/{wid}/files/list")
def listing(wid: str, path: str, request: Request):
    _owner(request)
    return _found(files.listing, wid, path)


@router.get("/api/ws/{wid}/files/read")
def read(wid: str, path: str, request: Request):
    _owner(request)
    return _found(files.read, wid, path)


@router.put("/api/ws/{wid}/files/read")
def save(wid: str, body: Save, request: Request):
    _owner(request)
    return _found(files.write, wid, body.path, body.text, body.stamp)
