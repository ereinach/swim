"""Connecting an outside service from where it is needed (connect.py): a `connect` card in a thread, and the
command-line tools of a workspace's Preferences (clis.py). Reads are anyone's of the workspace; every change is the
owner's click."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import clis, connect, store

router = APIRouter()


class Do(BaseModel):
    id: str  # as the block names it: railway, mcp:supabase, app:slack
    key: str = ""  # a tool's token: its name
    value: str = ""  # and its value
    route: int = 0  # a server of the catalog: which of its routes
    keys: dict[str, str] = {}  # and the keys that route still needs
    account: str = ""  # an app: an account the owner has already, to tick here


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner connects a service")


@router.get("/api/ws/{wid}/connect")
def connect_status(wid: str, ids: str = ""):
    """What a card asks for, as the workspace has it now. No `ids`: every command-line tool."""
    if not ids.strip():
        return {"items": [{**c, "ask": "cli:" + c["id"]} for c in clis.listing(store.workspace(wid))]}
    return {"items": connect.status(wid, [i for i in ids.split(",") if i.strip()][:20])}


@router.post("/api/ws/{wid}/connect")
def connect_do(wid: str, body: Do, request: Request):
    _owner(request)
    return connect.do(wid, body.id.strip().lower(), body.key, body.value, body.route, body.keys, body.account)


@router.post("/api/ws/{wid}/clis/{cid}/check")
def cli_check(wid: str, cid: str, request: Request):
    """Run the tool's read-only check again with the workspace's token."""
    _owner(request)
    ws = store.workspace(wid)
    clis.check(ws, clis.get(cid))
    return {**clis.status(ws, clis.get(cid)), "ask": "cli:" + cid}


@router.delete("/api/ws/{wid}/clis/{cid}")
def cli_disconnect(wid: str, cid: str, request: Request):
    _owner(request)
    return {**clis.disconnect(wid, cid), "ask": "cli:" + cid}
