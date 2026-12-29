"""Records: a workspace's typed data, and the one gate every write to it goes through.

    .swim/records/<type>/<id>.json    one record

A record is one item of one type: `{id, type, workspace, fields, created, updated}`, where
`created` and `updated` say when and by whom. Its type is a contract (a Pydantic model): each
field, its kind, its allowed values. See "Panels" in docs/VISION.md.

The gate is `create`, `update` and `remove`. Whoever writes (the owner in a screen, an agent,
a step, a source) goes through them, and says who they are (`by`). The gate:
- refuses what does not fit the type, with the reason (`Refused`);
- refuses a link to something that is not there, and the removal of a record others link to;
- notes who made the change and when, and commits it to the workspace's own history.

The files are the truth. There is no index yet: a list reads the type's folder.

The task, the event, the habit, the mail filter and the calendar filter. A task has three kinds: a goal (an outcome to reach), a group (tasks that
go together) and a task (a piece of work). They nest through `parent`: a goal stands on its own, a
group stands on its own or under a goal, a task goes anywhere, and a task under a task is a subtask.

A workspace's backlog is its tasks that are not a step of a thread's plan. A thread's plan is made
of task records too: each step is a record whose `thread` is that thread and whose `plan` is true
(`set_plan`, `plan`).

An event is a dated thing on the calendar, for the owner or for an agent (docs/CALENDAR.md). With an
alert, it is a reminder; the clock (clock.py) fires it. One that repeats is a series (`rrule`): its dates are
worked out, and one becomes a record of its own (`series`, `occurrence`) when it fires or is edited. Editing a
series says which dates (series.py). An event of a specialist (`agent`) is removed with it. The owner's events go to their own calendar
when the workspace has one: Swim holds them only as the fallback.

A task or an event may name the people it is about (`people`, ids in People): it then shows on
their page among what is coming up with them (`about`).

A habit is "when this Swim action happens, do that" (habits.py). Only the owner turns one on: a write
by anyone else leaves it off. A task that is added, done or blocked is such an action.

A calendar filter (`calfilter`) is a rule: the outside events it catches show on the workspace's Calendar panel (calendars.py).

A filter lets mail into the Inbox: conditions on a message's sender, recipients, subject and so on,
why it matters and the messages it was made from (mail.py). In Zero, which takes all mail no other workspace
takes, a filter is OUT (`out`): what it catches stays out of sight.

The Administration panel's four (books.py): the invoice (money a client owes the owner, or a bill the owner owes),
the payment (money that moved, tied to the invoice it settles), the filing (a tax return for one period) and the
fact (a number or a name the business is asked for). Amounts are whole cents. An invoice or a payment an agent
writes is not counted until the owner confirms it (`confirmed`).

Every type has `refs`, links no field holds, in the shape of RFC 8288's web links: `{href, rel, title, at, by}`
(links.py, docs/LINKS.md). The gate checks each one and drops one that repeats a field; one `about` a person goes into
`people` where the type has it. A ref never keeps what it points to from being removed: it then leads nowhere, and
Noctambulist says so.
"""
from __future__ import annotations

import re
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, ValidationError

from . import store


class Refused(ValueError):
    """The gate's answer to a write it does not store. The message is the reason."""


def Link(kind: str):
    """A field that points to another record of the workspace (or to a thread), by its id."""
    return Annotated[str | None, Field(default=None, json_schema_extra={"link": kind})]


def _many(v):
    return [] if v is None else [v] if isinstance(v, str) else v


def Links(kind: str):
    """A field that points to several records of the workspace, by their ids. One id alone, or none, as such a
    field was written when it held one, reads as a list."""
    return Annotated[list[str], BeforeValidator(_many), Field(default=[], json_schema_extra={"link": kind, "many": True})]


Day = Annotated[str | None, Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")]  # "2026-11-14"
People = list[Annotated[str, Field(pattern=r"^p-[0-9a-f]{8}$")]]  # people of the address book, by their id


def when(at: str) -> datetime:
    """A time as an event holds it, "2026-11-14T10:00" in the Mac's time zone (or with its offset), as a
    moment. A day alone ("2026-11-14", an event of the whole day) counts from 9 in the morning."""
    d = datetime.fromisoformat(at)
    if len(at) == 10:
        d = d.replace(hour=9)
    return d if d.tzinfo else d.astimezone()


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ref(Record):
    """A link no field holds (links.py): what it points to, how, and who said so when."""
    href: str
    rel: str = "related"
    title: str = ""
    at: str = ""
    by: str = ""


class Linked(Record):
    """A type of record: it may hold refs."""
    refs: list[Ref] = []


class Task(Linked):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    kind: Literal["task", "group", "goal"] = "task"
    status: Literal["todo", "run", "done", "block"] = "todo"  # as in a thread's plan
    owner: Literal["you", "agent"] = "you"  # who does it
    note: str = ""  # what it means, what done looks like
    blocked_by: Links("task")  # what it waits on: it is unlocked once they are all done
    thread: Link("thread")  # where it is worked on or talked about
    parent: Link("task")  # the goal, group or task it is under
    order: int = 0  # its place among the others
    plan: bool = False  # a step of its thread's plan, written by the thread's agent
    due: Day  # the day it is due: a deadline belongs to the work, not to the calendar
    origin: Link("thread")  # the thread it came up in, put aside for later
    people: People = []  # who it is about: it shows on their page
    postponed: Annotated[int, Field(ge=0)] = 0  # times the owner postponed it from their day (day.py); with no due day, it waits there

    @staticmethod
    def shape(wid: str, rid: str, f: dict) -> None:
        """How tasks nest. Raises `Refused`."""
        if f["plan"] and (f["kind"] != "task" or not f["thread"]):
            raise Refused("plan: a step of a plan is a task of a thread")
        up, seen = f["parent"], {rid}
        if not up:
            return
        above = get(wid, "task", up)["fields"]
        if f["kind"] == "goal":
            raise Refused("parent: a goal stands on its own")
        if f["kind"] == "group" and above["kind"] != "goal":
            raise Refused("parent: a group goes under a goal, or stands on its own")
        while up:  # it may not end up under itself
            if up in seen:
                raise Refused("parent: a task cannot be under itself")
            seen.add(up)
            up = get(wid, "task", up)["fields"]["parent"]

    @staticmethod
    def waits(wid: str, rid: str, f: dict) -> None:
        """A task may not end up waiting on itself, through others."""
        todo, seen = list(f["blocked_by"]), set()
        while todo:
            up = todo.pop()
            if up == rid:
                raise Refused("blocked_by: it would end up waiting on itself")
            if up not in seen:
                seen.add(up)
                todo += get(wid, "task", up)["fields"]["blocked_by"]


class Event(Linked):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    start: str  # "2026-11-14T10:00", or a day alone for the whole day
    end: str | None = None
    owner: Literal["you", "agent"] = "you"  # who it is for: the owner, or the agent of its thread
    alert: Annotated[int | None, Field(ge=0)] = 0  # minutes before the start; None: only shown on the calendar
    note: str = ""  # for an agent, what to do when it comes due
    thread: Link("thread")  # where it was promised; an agent's event runs there
    task: Link("task")
    people: People = []  # who it is with or about: it shows on their page
    done: bool = False
    rrule: str | None = None  # it repeats: an RRULE (rrule.py), and this record is the series
    series: Link("event")  # one date of a series, kept as its own record: fired, edited or cancelled
    occurrence: str | None = None  # the date of the series it stands for, as the series wrote it
    cancelled: bool = False  # that date was taken off the series
    agent: str | None = None  # the specialist it belongs to: its runs are that agent's, and it goes with it
    apart: bool | None = None  # an agent's date runs in a run thread of its own that reports to `thread` (clock.py);
    # None: a series apart, a single event in its thread

    @staticmethod
    def shape(wid: str, rid: str, f: dict) -> None:
        try:
            start, end = when(f["start"]), f["end"] and when(f["end"])
        except ValueError:
            raise Refused("start, end: a time is written 2026-11-14T10:00, or 2026-11-14 for the whole day") from None
        if end and end < start:
            raise Refused("end: an event ends after it starts")
        if f["rrule"]:
            from . import rrule
            if f["series"]:
                raise Refused("rrule: one date of a series does not repeat; change the series")
            try:
                rule = rrule.parse(f["rrule"])
            except ValueError as e:
                raise Refused(f"rrule: {e}") from None
            if rule["byhour"] and len(f["start"]) == 10:
                raise Refused("rrule: BYHOUR is for an event with a time, not a whole day")
            f["rrule"] = rrule.text(rule)
        if bool(f["series"]) != bool(f["occurrence"]):
            raise Refused("series, occurrence: a date of a series names both")
        if f["series"] and not get(wid, "event", f["series"])["fields"]["rrule"]:
            raise Refused("series: that event does not repeat")
        if f["agent"]:
            from . import agents  # agents reads records to list an agent's events
            try:
                agents.get(wid, f["agent"])
            except (KeyError, ValueError):
                raise Refused(f"agent: there is no agent {f['agent']!r} here") from None


class Habit(Linked):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    when: Literal["thread.started", "thread.replied", "turn.ended", "thread.merged", "thread.archived",
                  "branch.pushed", "task.created", "task.done", "task.blocked", "event.due", "command.run", "mail.waiting"]
    match: str = ""  # a pattern searched in the action's text (the command, the title); empty: every time
    do: Literal["run", "remind", "ask", "tell"]
    what: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]  # the command, or the instruction
    on: bool = False  # only the owner turns it on
    everywhere: bool = False  # kept in Zero: every workspace's
    agent: str | None = None  # one agent's threads only ("main" or a specialist's id)
    note: str = ""

    @staticmethod
    def shape(wid: str, rid: str, f: dict) -> None:
        try:
            re.compile(f["match"])
        except re.error as e:
            raise Refused(f"match: not a pattern ({e})") from None
        if f["everywhere"] and wid != "zero":
            raise Refused("everywhere: a habit for every workspace is kept in Zero")




class Condition(Record):
    field: Literal["from", "name", "domain", "to", "subject", "body", "label", "list"]  # what of a message it reads
    op: Literal["is", "contains", "ends_with"] = "is"  # case-insensitive
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Origin(Record):
    key: str  # the message, as mail.py names it
    sender: str = ""
    subject: str = ""
    date: str = ""


class Filter(Linked):
    """An IN filter: mail it catches shows in the Inbox (mail.py). An OUT filter (`out`), Zero's: what it
    catches stays out of Zero's Inbox."""
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    match: Literal["all", "any"] = "all"  # every condition, or one of them
    conditions: Annotated[list[Condition], Field(min_length=1, max_length=20)]
    why: str = ""  # why this mail matters to the owner
    origin: list[Origin] = []  # the messages it was made from
    out: bool = False  # keeps mail out of Zero rather than letting it in
    on: bool = True


class EventCondition(Record):
    field: Literal["title", "description", "guest", "domain", "organizer", "where", "calendar"]  # what of an event it reads (calendars.py)
    op: Literal["is", "contains", "ends_with"] = "contains"  # case-insensitive
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CalFilter(Linked):
    """A calendar rule: the outside events it catches show on the workspace's Calendar panel (calendars.py), read from
    the calendars it takes by rule. Proposed by a step, tested by Python, added by the owner, as a mail filter is."""
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    match: Literal["all", "any"] = "all"
    conditions: Annotated[list[EventCondition], Field(min_length=1, max_length=20)]
    why: str = ""
    origin: list[str] = []  # the events it was made from, as calendars.py names them
    on: bool = True


class CallCondition(Record):
    field: Literal["who", "address", "domain", "title", "said"]  # what of a call it reads (callroutes.py)
    op: Literal["is", "contains", "ends_with"] = "is"  # case-insensitive
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Route(Linked):
    """Where a recorded call goes (callroutes.py): the projects it concerns, or "zero" alone: it stays in Zero."""
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    match: Literal["all", "any"] = "all"
    conditions: Annotated[list[CallCondition], Field(min_length=1, max_length=20)]
    to: Annotated[list[str], Field(min_length=1, max_length=20)]  # workspace ids
    why: str = ""
    origin: list[str] = []  # the calls' threads in Zero it was learned from
    on: bool = True

    @staticmethod
    def shape(wid: str, rid: str, f: dict) -> None:
        if wid != "zero":
            raise Refused("a route is kept in Zero, which reads the calls")
        f["to"] = list(dict.fromkeys(f["to"]))
        if "zero" in f["to"] and len(f["to"]) > 1:
            raise Refused("to: a call stays in Zero, or goes to projects, not both")
        for w in f["to"]:
            try:
                store.workspace(w)
            except KeyError:
                raise Refused(f"to: there is no workspace {w!r}") from None


Dated = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]  # a day that must be said
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _once(wid: str, kind: str, rid: str, f: dict) -> None:
    """What came from a service (`external`, "stripe:in_1…") is kept once, however often it is met again."""
    if f["external"] and any(r["id"] != rid for r in find(wid, kind, external=f["external"])):
        raise Refused(f"external: {f['external']!r} is already here")


class Invoice(Linked):
    """Money owed (books.py). `in`: a client owes the owner. `out`: a bill or an expense of the owner's."""
    title: Text  # what it is for
    direction: Literal["in", "out"] = "in"
    party: str = ""  # who owes it, or who it is owed to, by name
    people: People = []  # the same, in People
    number: str = ""
    issued: Dated  # the day that decides the tax period it counts in
    due: Day
    subtotal: int  # before tax, in cents
    taxes: dict[str, int] = {}  # the sales tax on it, in cents, by its code in the regime ("gst", "qst")
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] = "CAD"
    category: str = ""
    source: str = ""  # a pointer to the document, the mail or the page it was read from
    external: str = ""  # its id where it was issued ("stripe:in_1…", "wave:…")
    task: Link("task")  # the task that chases it
    note: str = ""
    confirmed: bool = True  # the owner has seen it: an agent's waits for that

    @staticmethod
    def shape(wid: str, rid: str, f: dict) -> None:
        if f["due"] and f["due"] < f["issued"]:
            raise Refused("due: an invoice is due on or after the day it is issued")
        _once(wid, "invoice", rid, f)


class Payment(Linked):
    """Money that moved: a line of a statement, a payment notice, a payout."""
    date: Dated
    amount: int  # in cents: above zero it came in, below it went out
    label: str = ""  # as the statement or the notice says it
    account: str = ""  # the bank account or the service it moved through
    invoice: Link("invoice")  # what it settles
    filing: Link("filing")  # or the tax return it remits (or whose refund it is)
    source: str = ""  # a pointer to the statement or the notice
    external: str = ""  # its id at the source, or a mark of its statement line
    transfer: bool = False  # between the owner's own accounts (a payout to the bank): it settles nothing
    pair: str = ""  # a transfer seen on both sides: the `external` of the other side
    confirmed: bool = True  # the owner agrees it settles that invoice

    @staticmethod
    def shape(wid: str, rid: str, f: dict) -> None:
        if not f["amount"]:
            raise Refused("amount: a payment moves money")
        if f["transfer"] and f["invoice"]:
            raise Refused("transfer: money moved between the owner's accounts settles no invoice")
        if f["filing"] and (f["invoice"] or f["transfer"]):
            raise Refused("filing: what remits a return settles no invoice and is no transfer")
        _once(wid, "payment", rid, f)


class Filing(Linked):
    """A tax return for one period (books.py works out its figures until it is filed, then they are kept)."""
    regime: Text  # an entry of regimes.json
    start: Dated
    end: Dated
    due: Day
    status: Literal["open", "ready", "filed"] = "open"  # ready: the figures are checked and wait for the owner
    figures: dict[str, int] = {}  # each line of the return as it was filed, in cents
    remit: int = 0  # what it came to, in cents: above zero to pay to the tax office, below zero a refund to come
    filed: Day
    confirmation: str = ""  # the number the tax office gave back
    receipt: str = ""  # a pointer to the confirmation page kept
    task: Link("task")
    note: str = ""

    @staticmethod
    def shape(wid: str, rid: str, f: dict) -> None:
        if f["end"] < f["start"]:
            raise Refused("end: a period ends after it starts")
        if any(r["id"] != rid and r["fields"]["start"] == f["start"] for r in find(wid, "filing", regime=f["regime"])):
            raise Refused(f"start: there is already a filing for the period that starts {f['start']}")
        if f["status"] == "filed" and not f["filed"]:
            raise Refused("filed: a return that is filed says the day")


class Fact(Linked):
    """Something the business is asked for again and again: a registration number, the fiscal year, the bank."""
    title: Text
    value: str = ""
    note: str = ""


class Goal(Record):
    """One of the day's goals, a line the owner wrote in the morning box (day.py)."""
    id: Annotated[str, Field(pattern=r"^g\d+$")]
    text: Text
    workspace: str = "zero"  # the workspace it is for (`#slug`)
    task: str | None = None  # the task of that workspace's backlog it is tied to (`+`)
    people: People = []  # who it is about (`@`)
    done: bool = False
    done_at: str = ""
    carried: str = ""  # the day it was carried over from, at the evening review
    goal: str = ""  # the goal of the week it is under (`*`), by its id
    kind: Literal["action", "waiting"] = "action"  # waiting: on someone else; out of the day's score, carried by itself
    since: str = ""  # the day it started waiting
    word: str = ""  # the keyword it was written with ("attente", "waiting"): the nudge speaks its language
    nudged: str = ""  # the day its nudge was last offered in the morning box


class CheckIn(Record):
    """What the owner said when Swim asked where they were, on the hour (day.py)."""
    at: str
    text: str = ""
    done: list[str] = []  # the goals ticked then
    seen: list[str] = []  # what Swim had found out by itself then


class Review(Record):
    """The evening review of a day (day.py): a few words, and what goes on to the next one."""
    at: str
    text: str = ""
    carry: list[str] = []  # the goals carried to the next day
    postpone: list[str] = []  # the goals postponed: their task waits at the bottom of the day, counted
    drop: list[str] = []  # the goals let go: their task goes back to the backlog, with no due day


class Day(Linked):
    """A day of the owner's, kept in Zero: its goals and the check-ins on them (day.py)."""
    date: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    goals: list[Goal] = []
    checkins: list[CheckIn] = []
    review: Review | None = None
    freestyle: bool = False  # nothing takes over the screen that day; neutral in the stats


class WeekGoal(Record):
    """A goal of the week (day.py): the day's goals are grouped under it."""
    id: Annotated[str, Field(pattern=r"^\d{4}-W\d{2}-\d+$")]  # its week, then its number: never another week's
    text: Text
    done: bool = False
    done_at: str = ""


class Week(Linked):
    """A week of the owner's, kept in Zero: its goals (day.py)."""
    week: Annotated[str, Field(pattern=r"^\d{4}-W\d{2}$")]  # the ISO week, "2026-W50": Monday first
    goals: list[WeekGoal] = []




TYPES: dict[str, type[Record]] = {"task": Task, "event": Event, "habit": Habit, "filter": Filter, "calfilter": CalFilter, "route": Route,
                                  "invoice": Invoice, "payment": Payment, "filing": Filing, "fact": Fact, "day": Day, "week": Week}
MONEY = {"direction", "issued", "subtotal", "taxes", "amount", "invoice", "filing"}  # what the sums read
UNSEEN = ("invoice", "payment")  # what an agent writes is put to the owner (`confirmed`)
TRUSTED = ("you", "Stripe", "Wave")  # whose writes count at once: the owner, and a service Python reads itself (books.SERVICES)


def types() -> dict:
    """Each type's contract, as JSON Schema: what a view is generated from."""
    return {kind: model.model_json_schema() for kind, model in TYPES.items()}


# ------------------------------------------------------------------- files

def _model(kind: str) -> type[Record]:
    if kind not in TYPES:
        raise KeyError(kind)
    return TYPES[kind]


def _path(wid: str, kind: str, rid: str) -> Path:
    _model(kind)
    if not re.fullmatch(r"[0-9a-z-]+", rid):
        raise KeyError(rid)
    return store.state_dir(wid) / "records" / kind / f"{rid}.json"


def _whole(r: dict) -> dict:
    """A record as its type has it today: a field added since it was written reads as its default."""
    was = r["fields"]
    if r["type"] == "task" and "plan" not in was:  # before plans were marked: a thread's task its agent made
        was = {**was, "plan": bool(was.get("thread")) and r["created"]["by"] != "you"}
    fields = TYPES[r["type"]].model_fields
    was = {n: _many(v) if n in fields and (fields[n].json_schema_extra or {}).get("many") else v for n, v in was.items()}
    r["fields"] = {**{n: f.default for n, f in fields.items() if not f.is_required()}, **was}
    return r


def get(wid: str, kind: str, rid: str) -> dict:
    r = store.read_json(_path(wid, kind, rid))
    if r is None:
        raise KeyError(rid)
    return _whole(r)


def find(wid: str, kind: str, **where) -> list[dict]:
    """The workspace's records of one type, oldest first. `where` keeps those whose fields match."""
    _model(kind)
    folder = store.state_dir(wid) / "records" / kind
    found = store.kept_folder(folder, lambda: [_whole(r) for r in map(store.read_json, folder.glob("*.json")) if r])
    return sorted((r for r in found if all(r["fields"].get(k) == v for k, v in where.items())), key=lambda r: r["id"])


# ------------------------------------------------------------------- the gate

def _refs(wid: str, kind: str, rid: str, out: dict, by: str) -> None:
    """The refs as kept: checked, one `about` a person moved into `people`, none that repeats a field."""
    from . import links
    refs = []
    for x in out["refs"]:
        try:
            n = links.parse(x["href"])
        except links.Unknown as why:
            raise Refused(f"refs: {why}") from None
        if x["rel"] == "about" and "people" in out and n["kind"] == "person":
            pid = n["id"]
            from . import people
            try:
                people.get(pid)
            except (KeyError, ValueError):
                raise Refused(f"refs: there is no person {pid!r} in People") from None
            if pid not in out["people"]:
                out["people"] = [*out["people"], pid]
            continue
        refs.append(x)
    try:
        kept = {x["href"] for x in get(wid, kind, rid)["fields"].get("refs") or []} if rid else set()
    except KeyError:
        kept = set()
    try:
        out["refs"] = links.check_refs(wid, refs, links.uri(kind, wid, rid) if rid else "",
                                       links.field_links(wid, kind, rid or "new", out), by, kept)
    except links.Unknown as why:
        raise Refused(str(why)) from None


def _fit(wid: str, kind: str, fields: dict, rid: str = "", by: str = "") -> dict:
    """The fields as the type holds them, or `Refused`."""
    model = _model(kind)
    try:
        out = model.model_validate(fields).model_dump()
    except ValidationError as e:
        raise Refused("; ".join(f"{'.'.join(map(str, x['loc'])) or kind}: {x['msg']}" for x in e.errors())) from None
    for name, info in model.model_fields.items():
        to, target = (info.json_schema_extra or {}).get("link"), out[name]
        if not to or target is None:
            continue
        if isinstance(target, list):
            out[name] = target = list(dict.fromkeys(target))
        for one in target if isinstance(target, list) else [target]:
            if to == kind and one == rid:
                raise Refused(f"{name}: a {kind} cannot point to itself")
            try:
                store.get_thread(wid, one) if to == "thread" else get(wid, to, one)
            except KeyError:
                raise Refused(f"{name}: there is no {to} {one!r} in this workspace") from None
    if out.get("people"):
        from . import people
        out["people"] = list(dict.fromkeys(out["people"]))
        for pid in out["people"]:
            try:
                people.get(pid)
            except KeyError:
                raise Refused(f"people: there is no person {pid!r} in People") from None
    if "refs" in out:
        _refs(wid, kind, rid, out, by)
    if hasattr(model, "shape"):
        model.shape(wid, rid, out)
    if hasattr(model, "waits") and rid:  # a new record has nothing waiting on it yet
        model.waits(wid, rid, out)
    return out


def check(wid: str, kind: str, fields: dict, rid: str = "") -> str:
    """Why these fields would be refused for a record of this kind, or "" when they fit."""
    try:
        _fit(wid, kind, fields, rid, "you")
    except Refused as why:
        return str(why)
    return ""


def _who(by: str) -> str:
    by = (by or "").strip()
    if not by:
        raise Refused("a write says who makes it")
    return by




def _endless(kind: str, f: dict, by: str) -> None:
    """A series an agent makes has an end, or an agent it goes with: none repeats for ever behind the owner's back."""
    if kind == "event" and by != "you" and f.get("rrule") and not f.get("agent"):
        from . import rrule
        try:
            rule = rrule.parse(f["rrule"])
        except ValueError:
            return  # refused by the type, with the reason
        if not rrule.bounded(rule):
            raise Refused("rrule: a series an agent makes ends (COUNT or UNTIL), or belongs to an agent (agent)")


def create(wid: str, kind: str, fields: dict, by: str = "you", commit: bool = True) -> dict:
    by = _who(by)
    with store.lock:
        rid = f"{kind[0]}-{time.time_ns() // 1000:x}{secrets.token_hex(1)}"  # ids sort in the order of creation
        stamp = {"at": store.now(), "by": by}
        if kind == "habit" and by != "you":
            fields = {**fields, "on": False}
        if kind in UNSEEN and by not in TRUSTED:
            fields = {**fields, "confirmed": False}
        _endless(kind, fields, by)
        r = {"id": rid, "type": kind, "workspace": wid, "fields": _fit(wid, kind, fields, rid, by),
             "created": stamp, "updated": stamp}
        store.write_json(_path(wid, kind, rid), r)
    if commit:
        store.commit(wid, f"Add {kind} {rid} ({by})")
    _happened(wid, r, None, by)
    return r


def update(wid: str, kind: str, rid: str, changes: dict, by: str = "you", commit: bool = True) -> dict:
    """Change some fields. The others stay; the record as a whole must still fit its type."""
    by = _who(by)
    with store.lock:
        r = get(wid, kind, rid)
        if kind == "habit" and by != "you":
            changes = {**changes, "on": False}  # an agent's change is put to the owner again
        if kind in UNSEEN and by not in TRUSTED:
            changes = {k: v for k, v in changes.items() if k != "confirmed"}  # only the owner confirms
            if any(changes[k] != r["fields"].get(k) for k in MONEY & set(changes)):
                changes["confirmed"] = False  # and what it counts for changed: put to the owner again
        fields = _fit(wid, kind, {**r["fields"], **changes}, rid, by)
        if "rrule" in changes:
            _endless(kind, fields, by)
        if fields == r["fields"]:
            return r
        was = r["fields"]
        r["fields"], r["updated"] = fields, {"at": store.now(), "by": by}
        store.write_json(_path(wid, kind, rid), r)
    if commit:
        store.commit(wid, f"Update {kind} {rid}: {', '.join(sorted(changes))} ({by})")
    _happened(wid, r, was, by)
    _unblocked(wid, r, was, by)
    return r


def _unblocked(wid: str, r: dict, was: dict, by: str) -> None:
    """The owner settled a step of a plan that waited on them: once none waits, the thread no longer needs them."""
    f = r["fields"]
    if by != "you" or r["type"] != "task" or not f["plan"] or was["status"] != "block" or f["status"] == "block":
        return
    if not any(k["status"] == "block" for k in plan(wid, f["thread"])):
        store.update_thread(wid, f["thread"], needs_you=False)


def _happened(wid: str, r: dict, was: dict | None, by: str) -> None:
    """A task of the backlog added, done or blocked: an action habits may listen to. Not a plan's steps."""
    f = r["fields"]
    if r["type"] != "task" or f["plan"]:
        return
    from . import habits  # habits reads records
    where = f["thread"] or f["origin"]
    if was is None:
        habits.happened(wid, "task.created", f["title"], where, by)
    elif f["status"] != was["status"] and f["status"] in ("done", "block"):
        habits.happened(wid, "task.done" if f["status"] == "done" else "task.blocked", f["title"], where, by)


def remove(wid: str, kind: str, rid: str, by: str = "you", commit: bool = True) -> None:
    by = _who(by)
    with store.lock:
        gone = get(wid, kind, rid)
        for other, model in TYPES.items():
            names = [n for n, f in model.model_fields.items() if (f.json_schema_extra or {}).get("link") == kind]
            for r in find(wid, other) if names else []:
                if any(rid == r["fields"].get(n) or rid in (r["fields"].get(n) or []) for n in names):
                    raise Refused(f"{other} {r['id']} points to it; change that one first")
        _path(wid, kind, rid).unlink()
    if commit:
        store.commit(wid, f"Remove {kind} {rid} ({by})")


# ------------------------------------------------------------------- a thread's plan

def plans(wid: str) -> dict[str, list[dict]]:
    """Every thread's plan in the workspace: thread id -> its tasks, in order."""
    out: dict[str, list[dict]] = {}
    for r in sorted(find(wid, "task"), key=lambda r: (r["fields"]["order"], r["id"])):
        f = r["fields"]
        if f["thread"]:  # a step of the plan, or a task of the backlog tied to the thread
            out.setdefault(f["thread"], []).append(
                {"id": r["id"], "title": f["title"], "status": f["status"], "sub": f["plan"] and bool(f["parent"])})
    return out


def plan(wid: str, tid: str) -> list[dict]:
    return plans(wid).get(tid, [])


def set_plan(wid: str, tid: str, tasks: list[dict], by: str) -> list[dict]:
    """Make the thread's plan what its agent just wrote: `[{title, status, sub}]`, in order.

    A step that is still in the plan keeps its record, so its history follows it; one that left the
    plan is removed. Only the plan's own steps are touched: a task of the backlog tied to the thread
    stays. One commit for the whole plan.
    """
    with store.lock:
        mine = find(wid, "task", thread=tid, plan=True)
        known: dict[str, list[dict]] = {}
        for r in mine:
            known.setdefault(r["fields"]["title"], []).append(r)
        kept, top = set(), None
        for i, k in enumerate(tasks):
            fields = {"title": k["title"], "status": k["status"], "order": i, "thread": tid, "plan": True,
                      "parent": top if k.get("sub") else None}
            same = known.get(k["title"].strip())
            r = update(wid, "task", same.pop(0)["id"], fields, by, commit=False) if same else \
                create(wid, "task", {**fields, "owner": "agent"}, by, commit=False)
            kept.add(r["id"])
            if not k.get("sub"):
                top = r["id"]
        gone = [r for r in mine if r["id"] not in kept]
        for r in sorted(gone, key=lambda r: not r["fields"]["parent"]):  # subtasks before their parent
            try:
                remove(wid, "task", r["id"], by, commit=False)
            except Refused:  # something outside the plan points to it: it leaves the plan and stays
                update(wid, "task", r["id"], {"thread": None, "parent": None, "plan": False}, by, commit=False)
    store.commit(wid, f"Plan of {tid}: {len(tasks)} tasks ({by})")
    return plan(wid, tid)


# ------------------------------------------------------------------- about a person

def about(pid: str, wids: list[str]) -> list[dict]:
    """What is coming up with a person in these workspaces: the open tasks of the backlog and the events
    to come that name them, soonest first. A task with no due day comes last."""
    out, today = [], datetime.now().astimezone()
    for wid in wids:
        for r in find(wid, "task"):
            f = r["fields"]
            if pid in f["people"] and f["status"] != "done" and not f["plan"]:
                out.append({"type": "task", "id": r["id"], "workspace": wid, "title": f["title"], "when": f["due"] or "",
                            "status": f["status"], "owner": f["owner"], "thread": f["thread"] or f["origin"]})
        for r in find(wid, "event"):
            f = r["fields"]
            if pid in f["people"] and not f["done"] and when(f["end"] or f["start"]).date() >= today.date():
                out.append({"type": "event", "id": r["id"], "workspace": wid, "title": f["title"], "when": f["start"],
                            "owner": f["owner"], "thread": f["thread"]})
    return sorted(out, key=lambda x: (not x["when"], x["when"]))
