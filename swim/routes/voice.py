"""Voice: the token a page opens a Gemini Live session with, and the voice model's tools (voice.py).

All of it is the owner's: an agent never opens a voice session, nor answers for the owner's voice.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import habits, store, voice, voiceapps
from .threads import _send

router = APIRouter()


class Open(BaseModel):
    handle: str = ""  # the session to carry on, from its last sessionResumptionUpdate


class Ask(BaseModel):
    text: str
    said: str = ""  # the owner's own words since the last ask, as the session transcribed them


class Query(BaseModel):
    query: str


class Since(BaseModel):
    since: str = ""  # 24h, 3d, a day: voice.BRIEF_SINCE when empty


class Ref(BaseModel):
    ref: str


class Backlog(BaseModel):
    workspace: str = ""  # a name or an id; every one within reach when empty
    query: str = ""
    done: bool = False


class Page(BaseModel):
    url: str


class Span(BaseModel):
    start: str = ""  # the first day, YYYY-MM-DD: today when empty
    days: int = 1


class Edit(BaseModel):
    do: str
    event: str = ""
    title: str = ""
    start: str = ""
    end: str = ""
    calendar: str = ""
    notify: bool = False


class Find(BaseModel):
    query: str = ""
    days: int = voiceapps.MAIL_DAYS


class Key(BaseModel):
    key: str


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
    if any(close(wid, tid) for close in voice.CLOSE):  # an agent call where nothing was said
        return {"ok": True, "deleted": True}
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
    text, brief = voice.spoken(body.said, body.text)
    if not text:
        raise ValueError("empty message")
    first = not store.get_thread(wid, tid)["messages"]  # a thread started by voice: this names it
    if first and not store.get_thread(wid, tid).get("quick"):
        line = text.splitlines()[0]
        store.save_thread({**store.get_thread(wid, tid), "title": line[:70] + ("…" if len(line) > 70 else "")})
    t = store.add_message(wid, tid, "You", "user", text, pending=True, extra={"voice": True, **({"brief": brief} if brief else {})})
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


@router.post("/api/ws/{wid}/voice/threads")
def voice_find_threads(wid: str, body: Query, request: Request):
    """find_thread: the threads that hold the words, in every workspace this one's voice reaches (voice.reach)."""
    _owner(request)
    store.workspace(wid)
    found = voice.find_threads(wid, body.query)
    return {"found": found} if found else {"found": [], "note": f"No thread holds \"{body.query}\"."}


@router.post("/api/ws/{wid}/voice/tasks")
def voice_tasks(wid: str, body: Backlog, request: Request):
    """tasks: a backlog within reach, one line a task."""
    _owner(request)
    store.workspace(wid)
    try:
        return voice.tasks(wid, body.workspace, body.query, body.done)
    except ValueError as exc:
        return {"error": str(exc)}


@router.post("/api/ws/{wid}/voice/day")
def voice_day(wid: str, request: Request):
    """my_day: the owner's goals of the day and the week (from Zero all; elsewhere this workspace's)."""
    _owner(request)
    store.workspace(wid)
    return voice.my_day(wid)


@router.post("/api/ws/{wid}/voice/source")
def voice_source(wid: str, body: Ref, request: Request):
    """read_source: the passage a pointer leads to, as this workspace may read it."""
    _owner(request)
    store.workspace(wid)
    return voice.read_source(wid, body.ref)


@router.post("/api/ws/{wid}/voice/calendar")
def voice_calendar(wid: str, body: Span, request: Request):
    """calendar: the owner's events of a span, read from Google now (voiceapps.py). The owner's page asks, never an agent."""
    _owner(request)
    try:
        return voiceapps.calendar(wid, body.start, body.days)
    except ValueError as exc:
        return {"error": str(exc)}


@router.post("/api/ws/{wid}/threads/{tid}/voice/calendar")
def voice_calendar_edit(wid: str, tid: str, body: Edit, request: Request):
    """calendar_edit: what will change and its word. Nothing is done until the owner says it (voice_heard)."""
    _owner(request)
    try:
        return voiceapps.calendar_edit(wid, tid, body.do, body.event, body.title, body.start, body.end, body.calendar, body.notify)
    except ValueError as exc:
        return {"error": str(exc)}


@router.post("/api/ws/{wid}/voice/mail")
def voice_mail(wid: str, body: Find, request: Request):
    """find_mail: the conversations Swim holds that hold the words. Read only."""
    _owner(request)
    store.workspace(wid)
    return voiceapps.find_mail(wid, body.query, body.days)


@router.post("/api/ws/{wid}/voice/mail/read")
def voice_mail_read(wid: str, body: Key, request: Request):
    """read_mail: one conversation, from what Swim holds. Nothing is marked read."""
    _owner(request)
    store.workspace(wid)
    return voiceapps.read_mail(wid, body.key)


@router.post("/api/ws/{wid}/threads/{tid}/voice/approvals/{aid}")
def voice_heard(wid: str, tid: str, aid: str, body: Heard, request: Request):
    """answer_approval: Swim looks for the approval's word in the owner's own speech."""
    _owner(request)
    return voice.heard(wid, tid, aid, body.transcript)
