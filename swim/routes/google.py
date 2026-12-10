"""The owner's Google Cloud project: sign in once, read which APIs are enabled (googleapis.py). The owner's only."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from .. import catalog, googleapis

router = APIRouter()


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner connects a Google project")
    if not getattr(request.state, "local", True):
        raise HTTPException(403, "sign in to Google from the computer Swim runs on: Google sends the answer back to it")


def _view() -> dict:
    s = googleapis.status()
    return {**s, **googleapis.matched(catalog.services(), s["enabled"])}


@router.get("/api/google")
def google_status(request: Request):
    _owner(request)
    return _view()


@router.post("/api/google/connect")
def google_connect(request: Request):
    """The Google sign-in address to open; Google sends the owner back to /api/google/callback."""
    _owner(request)
    try:
        return {"url": googleapis.begin(f"{request.url.scheme}://{request.headers.get('host')}/api/google/callback")}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/google/callback")
def google_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    _owner(request)
    try:
        if error or not code:
            raise ValueError(error or "Google sent no code")
        googleapis.finish(state, code)
        said, ok = "Signed in. Swim read the APIs your project has enabled. You can close this tab.", True
    except ValueError as e:
        said, ok = str(e), False
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><title>Google</title><body style='font:16px system-ui;padding:48px'>"
                        f"<h2>{'Done' if ok else 'Not connected'}</h2><p>{said.replace('<', '&lt;')}</p>")


@router.post("/api/google/refresh")
def google_refresh(request: Request):
    _owner(request)
    try:
        googleapis.refresh()
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _view()


@router.delete("/api/google")
def google_disconnect(request: Request):
    _owner(request)
    googleapis.disconnect()
    return _view()
