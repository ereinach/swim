"""Tool preferences and the approvals an agent waits on."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import permissions
from .threads import full

router = APIRouter()

class ToolCall(BaseModel):
    tool: str
    input: dict = {}
    risk: str = ""  # why the call cannot be taken back: always put to the owner


class Answer(BaseModel):
    answer: str


class ToolPref(BaseModel):
    tool: str
    pref: str | None = None


@router.put("/api/tools")
def set_global_tool(body: ToolPref):
    """A global tool preference: allow, ask or deny. Null clears it."""
    return permissions.set_global(body.tool, body.pref)


@router.put("/api/ws/{wid}/tools")
def set_workspace_tool(wid: str, body: ToolPref):
    """A workspace's own preference for a tool. Null goes back to the global one."""
    return permissions.set_workspace(wid, body.tool, body.pref)


@router.post("/api/ws/{wid}/tools/ask-again")
def ask_again(wid: str, request: Request):
    """The owner's "Make them ask again": the workspace's own Always accept that go further than its Tools notch are
    set back to ask (permissions.further). The global ones are left as they are, but from Zero, whose they are."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner sets what is asked")
    return {"asked": permissions.ask_again(wid)}


@router.post("/api/ws/{wid}/threads/{tid}/approvals")
def request_approval(wid: str, tid: str, body: ToolCall):
    """Called by the gate when an agent needs a tool: allow, deny, or wait for the owner."""
    return permissions.request(wid, tid, body.tool, body.input, body.risk)


@router.get("/api/ws/{wid}/threads/{tid}/approvals/{aid}")
def poll_approval(wid: str, tid: str, aid: str):
    return permissions.poll(wid, tid, aid)


@router.post("/api/ws/{wid}/threads/{tid}/approvals/{aid}")
def answer_approval(wid: str, tid: str, aid: str, body: Answer):
    """The owner's answer: always, session, once, deny or never."""
    return full(permissions.answer(wid, tid, aid, body.answer))
