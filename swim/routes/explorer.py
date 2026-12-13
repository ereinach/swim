"""The explorer's routes (explorer.py): this machine's folders listed, a file peeked at, an image for its thumbnail,
a new folder. The owner's only: an agent reads the disk from its own shell."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import explorer

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner browses here: an agent reads the disk itself")


class NewFolder(BaseModel):
    path: str
    name: str


@router.get("/api/folders")
def folders(request: Request, path: str = "", hidden: bool = False):
    """The entries of `path` (home by default), folders first."""
    _owner(request)
    return explorer.listing(path, hidden)


@router.post("/api/folders")
def make_folder(body: NewFolder, request: Request):
    _owner(request)
    return {"path": explorer.make_folder(body.path, body.name)}


@router.get("/api/folders/peek")
def peek(path: str, request: Request):
    _owner(request)
    try:
        return explorer.peek(path)
    except KeyError:
        raise HTTPException(404, "There is no such file or folder here.")


@router.get("/api/folders/image")
def image(path: str, request: Request):
    _owner(request)
    p, kind = explorer.image(path)
    # Shown as an <img> only: opened on its own, an SVG must run nothing on Swim's address.
    return FileResponse(p, media_type=kind, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
                                                     "Cache-Control": "private, max-age=60"})
