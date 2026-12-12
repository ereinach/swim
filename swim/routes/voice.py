"""Voice: the token a page opens a Gemini Live session with, and the voice model's tools (voice.py).

All of it is the owner's: an agent never opens a voice session, nor answers for the owner's voice.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import habits, store, voice
from .threads import _send

router = APIRouter()


class Open(BaseModel):
    handle: str = ""  # the session to carry on, from its last sessionResumptionUpdate


class Ask(BaseModel):
    text: str


class Query(BaseModel):
    query: str


class Since(BaseModel):
    since: str = ""  # 24h, 3d, a day: voice.BRIEF_SINCE when empty


class Ref(BaseModel):
    ref: str


class Page(BaseModel):
    url: str


class Heard(BaseModel):
    transcript: str = ""  # what the owner said since the question, as the session transcribed it


class Told(BaseModel):
    last: int | None = None  # the thread's own replies told, up to this message
    follow: dict[str, str] = {}  # a thread followed ("<workspace>/<id>"): how it stood when told


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner talks in a voice session")


@router.get("/api/ws/{wid}/voice")
def voice_status(wid: str):
    """Whether a Gemini key is within reach, and the model."""
    store.workspace(wid)
    return voice.status(wid)


@router.post("/api/ws/{wid}/threads/{tid}/voice")
def voice_open(wid: str, tid: str, body: Open, request: Request):
    _owner(request)
    try:
        return voice.resume_session(wid, tid, body.handle) if body.handle else voice.open_session(wid, tid)
    except voice.NoKey as exc:
        raise HTTPException(409, str(exc)) from None
    except voice.Refused as exc:
        raise HTTPException(502, str(exc)) from None


@router.delete("/api/ws/{wid}/threads/{tid}/voice")
def voice_close(wid: str, tid: str, request: Request):
    _owner(request)
    t = voice.close_session(wid, tid)
    if not t["messages"] and not t.get("quick") and not t.get("run"):  # started by voice, hung up before a word
        store.delete_thread(wid, tid)
        return {"ok": True, "deleted": True}
    return {"ok": True}


@router.get("/api/ws/{wid}/threads/{tid}/voice/news")
def voice_news(wid: str, tid: str, since: int = 0):
    return voice.news(wid, tid, since)


@router.post("/api/ws/{wid}/threads/{tid}/voice/ask")
def voice_ask(wid: str, tid: str, body: Ask, request: Request):
    """ask_agent: the owner's words, passed on by the voice model, as a message of theirs marked spoken."""
    _owner(request)
    text = body.text.strip()
    if not text:
        raise ValueError("empty message")
    first = not store.get_thread(wid, tid)["messages"]  # a thread started by voice: this names it
    if first and not store.get_thread(wid, tid).get("quick"):
        line = text.splitlines()[0]
        store.save_thread({**store.get_thread(wid, tid), "title": line[:70] + ("…" if len(line) > 70 else "")})
    t = store.add_message(wid, tid, "You", "user", text, pending=True, extra={"voice": True})
    sent = t["messages"][-1]["id"]
    habits.happened(wid, "thread.started" if first else "thread.replied", text, tid)
    t = _send(wid, t, [])
    return {"sent": sent, "running": bool(t.get("run"))}


@router.post("/api/ws/{wid}/threads/{tid}/voice/told")
def voice_told(wid: str, tid: str, body: Told, request: Request):
    """The follow-ups the voice gave the owner: not given again, in this session or the next."""
    _owner(request)
    return voice.told(wid, tid, body.last, body.follow)


@router.post("/api/ws/{wid}/voice/look_up")
def voice_look_up(wid: str, body: Query):
    return {"found": voice.look_up(wid, body.query)}


@router.post("/api/ws/{wid}/voice/page")
def voice_page(wid: str, body: Page, request: Request):
    """read_page: the text of one public web page, for the voice. The owner's page asks, never an agent."""
    _owner(request)
    store.workspace(wid)
    return voice.read_page(body.url)


@router.post("/api/ws/{wid}/voice/briefing")
def voice_briefing(wid: str, body: Since):
    """briefing: what is going on, as text; from Zero every workspace's, elsewhere this one's (voice.reach)."""
    store.workspace(wid)
    return {"text": voice.brief(wid, body.since)}


@router.post("/api/ws/{wid}/voice/thread")
def voice_thread(wid: str, body: Ref):
    """read_thread: the last messages of a thread the voice names, within what this workspace sees."""
    store.workspace(wid)
    return voice.read_thread(wid, body.ref)


@router.post("/api/ws/{wid}/threads/{tid}/voice/approvals/{aid}")
def voice_heard(wid: str, tid: str, aid: str, body: Heard, request: Request):
    """answer_approval: Swim looks for the approval's word in the owner's own speech."""
    _owner(request)
    return voice.heard(wid, tid, aid, body.transcript)
