"""The owner's day (day.py): the morning box, the page "My day", the take-over on the hour and the guardian's voice.
Everything here is the owner's: an agent reads the day (`GET /api/day`) and is refused the rest."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import actions, day, store

router = APIRouter()


class Goals(BaseModel):
    lines: list[str]


class Drop(BaseModel):
    workspace: str
    task: str


class Tick(BaseModel):
    done: bool
    on: str = ""  # the day of the sheet, when it is not today's


class Kind(BaseModel):
    kind: str  # "action" or "waiting"
    on: str = ""


class Free(BaseModel):
    on: bool = True


class Week(BaseModel):
    lines: list[str]


class WeekTick(BaseModel):
    done: bool


class CheckIn(BaseModel):
    text: str = ""
    done: list[str] = []
    on: str = ""


class Review(BaseModel):
    text: str = ""
    carry: list[str] = []  # the open goals that go on to the next day
    postpone: list[str] = []  # the ones postponed
    drop: list[str] | None = None  # the ones let go; given, every other open goal goes on to the next day
    on: str = ""


class Shown(BaseModel):
    hour: str


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner answers for their day")


@router.get("/api/day")
def today(on: str = ""):
    """Today (or the day `on`): the goals, what Swim found out about each, the check-ins."""
    return day.view(on=on)


@router.get("/api/day/stats")
def stats(request: Request):
    """How the days went: rates, the 30-day strip, the averages, and what served each goal of the week."""
    _owner(request)
    return day.stats()


@router.get("/api/day/look")
def look(request: Request, calling: bool = False):
    """What the page shows now: the morning box, the take-over of the hour, words to say out loud."""
    _owner(request)
    return day.look(calling=calling)


@router.post("/api/day/goals")
def goals(body: Goals, request: Request):
    _owner(request)
    return day.set_goals(body.lines)


@router.post("/api/day/goals/{gid}")
def tick(gid: str, body: Tick, request: Request):
    _owner(request)
    return day.tick(gid, body.done, on=body.on)


@router.post("/api/day/goals/{gid}/kind")
def kind(gid: str, body: Kind, request: Request):
    """A goal switched between an action and a waiting item."""
    _owner(request)
    try:
        return day.set_kind(gid, body.kind, on=body.on)
    except KeyError:
        raise HTTPException(404, "no such goal that day") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/api/day/freestyle")
def freestyle(body: Free, request: Request):
    """Today freestyle (nothing takes over the screen), or back to the usual."""
    _owner(request)
    return day.freestyle(body.on)


@router.get("/api/day/week")
def week():
    """This week's goals."""
    return day.week_view()


@router.post("/api/day/week")
def week_add(body: Week, request: Request):
    _owner(request)
    return day.set_week(body.lines)


@router.post("/api/day/week/{gid}")
def week_tick(gid: str, body: WeekTick, request: Request):
    _owner(request)
    return day.week_tick(gid, body.done)


@router.delete("/api/day/week/{gid}")
def week_drop(gid: str, request: Request):
    """A goal of the week removed: what was under it stays, under no goal."""
    _owner(request)
    return day.week_drop(gid)


@router.post("/api/day/postpone")
def postpone(body: Drop, request: Request):
    """An unfinished task postponed: it waits at the bottom of the day, counted."""
    _owner(request)
    return day.postpone(body.workspace, body.task)


@router.post("/api/day/drop")
def drop(body: Drop, request: Request):
    """An unfinished or postponed task deleted from the day: its task has no due day."""
    _owner(request)
    return day.let_go(body.workspace, body.task)


class Merge(BaseModel):
    workspace: str
    task: str
    twins: list[str]


@router.post("/api/day/merge")
def merge(body: Merge, request: Request):
    """Tasks with the same title made one: the twins merged into `task`."""
    _owner(request)
    try:
        return day.merge(body.workspace, body.task, body.twins)
    except actions.Refused as exc:
        raise HTTPException(400, str(exc)) from None


@router.post("/api/day/checkin")
def check_in(body: CheckIn, request: Request):
    _owner(request)
    return day.check_in(body.text, body.done, on=body.on)


@router.post("/api/day/review")
def review(body: Review, request: Request):
    """The evening review: a few words, and what goes on to the next day."""
    _owner(request)
    return day.review(body.text, body.carry, on=body.on, postpone=body.postpone, drop=body.drop)


@router.post("/api/day/skip")
def skip(request: Request, what: str = "morning"):
    """The morning box or the evening review put off: it comes back after the minutes set."""
    _owner(request)
    if what not in ("morning", "evening", "working"):
        raise HTTPException(400, "what is morning, evening or working")
    return day.skip(what=what)


@router.post("/api/day/shown")
def shown(body: Shown, request: Request):
    _owner(request)
    return day.shown(body.hour)


@router.get("/api/day/tasks")
def tasks(ws: str = "", q: str = ""):
    """The tasks of the backlog the morning box's `+` lists: of one workspace, or of all, open ones first by due day."""
    wids = [ws] if ws else [w["id"] for w in store.workspaces()]
    q = q.strip().lower()
    out = []
    for wid in wids:
        try:
            found = day._tasks(wid)
        except KeyError:
            continue
        for r in found:
            f = r["fields"]
            if f["status"] == "done" or (q and q not in f["title"].lower()):
                continue
            out.append({"id": r["id"], "workspace": wid, "title": f["title"], "due": f["due"] or ""})
    out.sort(key=lambda t: (not t["due"], t["due"], t["title"].lower()))
    return out[:40]

