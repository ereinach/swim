"""The address book: people and the interactions with them."""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .. import directory, people, portrait, records, store
from .common import Text
from .threads import summary

router = APIRouter()

class Person(BaseModel):
    """What is sent to add or edit a person. A field left out is left as it is."""
    name: str | None = None
    company: str | None = None
    role: str | None = None
    city: str | None = None
    birthday: str | None = None
    notes: str | None = None
    note: str | None = None  # one more dated line of notes
    emails: list[str] | None = None
    phones: list[str] | None = None
    links: list[str] | None = None
    tags: list[str] | None = None
    every: int | None = None  # days between contacts; 0 for no reminder
    workspaces: list[str] | None = None
    link: str | None = None  # one more workspace they are linked to
    relations: list[dict] | None = None  # [{"to": person id, "kind": "introduced by"}]
    refs: list[dict] | None = None  # links no field holds (links.py): [{"href", "rel", "title"}], the whole list
    by: str = "you"
    force: bool = False  # add them even if they may already be there


class Interaction(BaseModel):
    people: list[str]
    summary: str
    date: str = ""  # today when left out
    channel: str = "other"
    workspace: str = ""
    thread: str = ""
    by: str = "you"
    cite: list[str] = []  # pointers to where it happened (sources.py)


class Pair(BaseModel):
    a: str
    b: str


# The owner's address book, kept once in Zero. `ws` narrows a list to the people linked to a workspace.

@router.get("/api/people")
def people_list(q: str = "", ws: str = "", due: bool = False, limit: int = 200):
    return people.find(q, ws, due, limit)


@router.post("/api/people")
def add_person(body: Person):
    try:
        return people.create(body.model_dump(exclude_none=True), body.by, body.force)
    except people.Known as known:
        return JSONResponse({"detail": "They may already be here. Use one of `people`, or send \"force\": true to add someone else.",
                             "people": known.people}, status_code=409)


def _seat(request: Request, ws: str) -> str:
    """The workspace a call may look from: an agent's own, unless it is Zero's."""
    home = getattr(request.state, "agent", None)
    return ws if not home or home == "zero" else home


@router.get("/api/people/suggest")
def people_suggest(request: Request, ws: str = "zero", q: str = "", limit: int = 12):
    """Who could be added to the workspace's People: the address book's other people, and the people
    the owner wrote to from its mailboxes who are in no one's card yet (directory.py)."""
    return directory.suggest(_seat(request, ws), q, max(1, min(limit, 50)))


@router.get("/api/people/duplicates")
def people_duplicates():
    return people.duplicates()


@router.post("/api/people/merge")
def merge_people(body: Pair):
    """One person: `a` takes everything `b` has."""
    return people.merge(body.a, body.b)


@router.post("/api/people/unmerge")
def unmerge_people(body: Text):
    return people.unmerge(body.text)


@router.post("/api/people/distinct")
def distinct_people(body: Pair):
    people.distinct(body.a, body.b)
    return {"ok": True}


def _imported(source: str, records: list[dict]) -> dict:
    return {"source": source, **people.observe(source, records), "duplicates": len(people.duplicates())}


@router.post("/api/people/import/contacts")
def import_contacts():
    """Read this Mac's Contacts. macOS asks the owner once to allow it."""
    return _imported("mac", people.mac_contacts())


@router.post("/api/people/import")
async def import_people(request: Request, name: str = ""):
    """A vCard file or LinkedIn's Connections.csv, sent as the raw body."""
    if int(request.headers.get("content-length") or 0) > store.UPLOAD_MAX:
        raise ValueError(f"a file is at most {store.UPLOAD_MAX // (1024 * 1024)} MB")
    return _imported(*people.read_file(name, await request.body()))


def _page(request: Request, pid: str) -> dict:
    """A person with their timeline, their mail conversations and what is coming up with them. An agent
    sees what is coming up in its own workspace only. Reading it has their mail asked for again when it
    is a day old, and what we know written again when something changed."""
    p = people.view(pid)
    home = getattr(request.state, "agent", None)
    wids = [w for w in ["zero", *p["workspaces"]] if not home or home == "zero" or w == home]
    directory.look(pid)
    portrait.soon(pid)
    return {**p, "mail": directory.conversations(p), "upcoming": records.about(pid, wids)}


@router.get("/api/people/{pid}")
def person(request: Request, pid: str):
    return _page(request, pid)


@router.patch("/api/people/{pid}")
def patch_person(request: Request, pid: str, body: Person):
    people.update(pid, body.model_dump(exclude_none=True), body.by)
    return _page(request, pid)


class Domain(BaseModel):
    domain: str


@router.get("/api/people/domain/{domain}")
def people_at(domain: str):
    """Who in People has an address at a domain, before the owner takes it out."""
    return {"domain": domain.lower(), "people": [{"id": p["id"], "name": p["name"]} for p in people.at_domain(domain)]}


@router.post("/api/people/domain/remove")
def drop_domain(body: Domain, request: Request):
    """Take a domain out of People (people.drop_domain): its mail is read as a stranger's again. The owner's only."""
    if getattr(request.state, "agent", None):
        return JSONResponse({"detail": "only the owner takes a domain out of People"}, status_code=403)
    try:
        return people.drop_domain(body.domain)
    except ValueError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)


@router.delete("/api/people/{pid}")
def remove_person(pid: str):
    people.delete(pid)
    return {"ok": True}



@router.post("/api/interactions")
def log_interaction(body: Interaction):
    return people.log(body.people, body.summary, body.date, body.channel, body.workspace, body.thread, body.by, body.cite)


@router.delete("/api/interactions/{iid}")
def remove_interaction(iid: str):
    people.unlog(iid)
    return {"ok": True}
