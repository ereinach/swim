"""The specialists and the skills library."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import agents, budget, hire, lessons, store
from .common import PORT
from .records import _caller

router = APIRouter()

# The specialists the owner hires (agents.py): general ones and this workspace's, their skills,
# what they have learned, and the skills library. A general agent is reached through any workspace.

class NewAgent(BaseModel):
    name: str
    description: str = ""
    instructions: str = ""
    model: str = ""
    scope: str = "workspace"  # or "global": usable in every workspace
    by: str = "you"
    setup: bool = True  # open its setup thread, where it reads its brief and sets its clock (hire.py)
    setup_model: str = ""  # the model of that first turn; "" the workspace's


class AgentPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    model: str | None = None
    instructions: str | None = None
    cheatsheet: str | None = None
    here_brief: str | None = None  # a general agent's brief adapted to this workspace; "" drops it
    scope: str | None = None  # moves it between general and this workspace


class AgentImport(BaseModel):
    paths: list[str] = []  # Claude Code agents on this computer, as listed in `importable`
    url: str = ""  # or the address of an agent's markdown file or zip
    scope: str = "workspace"


class SkillAdd(BaseModel):
    url: str = ""  # the address of a SKILL.md or of a zip of the skill's folder
    adopt: str = ""  # or the id of a skill of the library, put on the agent's list
    scope: str = "workspace"  # for the library: this workspace's, or "global"
    tags: list[str] = []  # the owner's tags for a skill added to the library


class SkillRepo(BaseModel):
    repo: str = ""  # a GitHub repo, `owner/name`, to search for skills
    tags: list[str] = []  # or the owner's tags for a skill


class Hire(BaseModel):
    adapt: bool = False  # open a first thread where it rewrites its brief for this workspace (hire.adapt)
    model: str = ""  # the model of that thread's first turn; "" the workspace's


class Undo(BaseModel):
    id: str
    where: str = "own"  # or "here": what a general agent keeps about this workspace


async def _sent(request: Request) -> bytes:
    if int(request.headers.get("content-length") or 0) > agents.FETCH_MAX:
        raise ValueError(f"a file is at most {agents.FETCH_MAX // (1024 * 1024)} MB")
    return await request.body()


@router.get("/api/ws/{wid}/agents")
def list_agents(wid: str):
    used = agents.users(wid)
    return {"agents": agents.listing(wid), "library": [{**s, "agents": used.get(s["path"], [])} for s in agents.library(wid)], "importable": agents.importable(wid),
            "hireable": agents.hireable(wid)}


@router.post("/api/ws/{wid}/agents")
def add_agent(wid: str, body: NewAgent, request: Request):
    if not body.name.strip():
        raise ValueError("an agent needs a name")
    a = agents.create(wid, body.name, body.description, body.instructions, body.model.strip(), body.scope,
                      _caller(request, wid, True, body.by))
    if body.setup:
        a["setup_thread"] = hire.start(wid, a["id"], PORT, body.setup_model.strip())
    return a


@router.post("/api/ws/{wid}/agents/import")
def import_agents(wid: str, body: AgentImport):
    if body.url.strip():
        return [agents.import_url(wid, body.url, body.scope)]
    return agents.import_claude(wid, body.paths, body.scope)


@router.post("/api/ws/{wid}/agents/upload")
async def upload_agent(wid: str, request: Request, name: str = "", scope: str = "workspace"):
    """An agent's markdown file, or a zip of its folder, sent as the raw body."""
    return agents.import_file(wid, name or "agent.md", await _sent(request), scope)


@router.get("/api/ws/{wid}/agents/{aid}")
def get_agent(wid: str, aid: str):
    return {**agents.view(wid, aid), "clock": hire.clock(wid, aid), "budget": budget.view(aid), "background": _background(wid, aid),
            "lessons": lessons.of(wid, aid)}


def _background(wid: str, aid: str) -> list[dict]:
    """Its threads where only agents talk (store.quiet), newest first: out of the owner's lists, so listed here."""
    return [{"id": t["id"], "title": t["title"], "updated": t["updated"], "needs_you": bool(t["needs_you"]), "parent": t.get("parent")}
            for t in store.thread_heads(wid, shared=True)
            if t.get("agent_id") == aid and t.get("background") and not t["archived"]]


@router.get("/api/ws/{wid}/agents/{aid}/clock")
def agent_clock(wid: str, aid: str):
    """Its events still to come and the habits of its threads: the setup card, and its page."""
    agents.get(wid, aid)
    return hire.clock(wid, aid)


@router.get("/api/ws/{wid}/agents/{aid}/file")
def agent_file(wid: str, aid: str, name: str, here: bool = False):
    return {"name": name, "text": agents.read_file(wid, aid, name, here)}


@router.patch("/api/ws/{wid}/agents/{aid}")
def patch_agent(wid: str, aid: str, body: AgentPatch):
    return agents.update(wid, aid, body.model_dump())


@router.delete("/api/ws/{wid}/agents/{aid}")
def remove_agent(wid: str, aid: str):
    agents.delete(wid, aid)
    return {"ok": True}


@router.post("/api/ws/{wid}/agents/{aid}/hire")
def hire_agent(wid: str, aid: str, body: Hire):
    """Take one of Zero's agents into this workspace, as it is or adapted to it. Again on one hired adapts it."""
    a = agents.hire(wid, aid)
    if body.adapt:
        a["adapt_thread"] = hire.adapt(wid, aid, PORT, body.model.strip())
    return a


@router.delete("/api/ws/{wid}/agents/{aid}/hire")
def let_go_agent(wid: str, aid: str):
    agents.let_go(wid, aid)
    return {"ok": True}


@router.post("/api/ws/{wid}/agents/{aid}/skills")
def add_agent_skill(wid: str, aid: str, body: SkillAdd):
    return agents.adopt(wid, aid, body.adopt) if body.adopt else agents.put_skill(wid, aid, url=body.url)


@router.post("/api/ws/{wid}/agents/{aid}/skills/upload")
async def upload_agent_skill(wid: str, aid: str, request: Request, name: str = ""):
    return agents.put_skill(wid, aid, name, await _sent(request))


@router.delete("/api/ws/{wid}/agents/{aid}/skills/{sid}")
def remove_agent_skill(wid: str, aid: str, sid: str):
    agents.remove_skill(wid, aid, sid)
    return {"ok": True}


@router.post("/api/ws/{wid}/agents/{aid}/undo")
def undo_agent_change(wid: str, aid: str, body: Undo):
    return agents.undo(wid, aid, body.id, body.where)


@router.post("/api/ws/{wid}/agents/{aid}/lessons/seen")
def lessons_seen(wid: str, aid: str, request: Request):
    """The owner looked at what the agent learned: its new lessons are counted no more."""
    if getattr(request.state, "agent", None):
        raise ValueError("only the owner sees an agent's lessons")
    lessons.seen(wid, aid)
    return {"ok": True}


@router.post("/api/ws/{wid}/agents/{aid}/lessons/{lid}/undo")
def undo_lesson(wid: str, aid: str, lid: str, request: Request):
    """Take back what the agent changed in how it works in one turn, on the owner's click."""
    if getattr(request.state, "agent", None):
        raise ValueError("only the owner undoes a lesson")
    return lessons.undo(wid, aid, lid)


@router.get("/api/ws/{wid}/skills")
def list_library(wid: str):
    """The library's skills here, for the chat to complete a `/name` as it is typed."""
    return [{k: s[k] for k in ("id", "name", "description", "scope", "tags")} for s in agents.library(wid)]


@router.get("/api/ws/{wid}/skills/find")
def find_skills(wid: str, q: str = "", repo: str = "", tag: str = "", limit: int = 30):
    """Skills in the repos Swim searches (skillfind.py), for the catalogue's Find tab."""
    from .. import skillfind
    return skillfind.find(wid, q, repo, tag, limit)


@router.get("/api/ws/{wid}/skills/repos")
def skill_repos(wid: str):
    from .. import skillfind
    return skillfind.repos()


@router.post("/api/ws/{wid}/skills/repos")
def add_skill_repo(wid: str, body: SkillRepo):
    from .. import skillfind
    return skillfind.add_repo(body.repo)


@router.delete("/api/ws/{wid}/skills/repos")
def remove_skill_repo(wid: str, repo: str):
    from .. import skillfind
    return skillfind.remove_repo(repo)


@router.post("/api/ws/{wid}/skills/{sid}/tags")
def tag_library_skill(wid: str, sid: str, body: SkillRepo, scope: str = "workspace"):
    return agents.set_tags(wid, sid, body.tags, scope)


@router.get("/api/ws/{wid}/skills/file")
def skill_file(wid: str, path: str):
    """The SKILL.md a reply used, for the owner to read."""
    return {"name": Path(path).parent.name, "text": agents.skill_text(wid, path)}


@router.post("/api/ws/{wid}/skills")
def add_library_skill(wid: str, body: SkillAdd):
    s = agents.put_skill(wid, "", url=body.url, scope=body.scope)
    return agents.set_tags(wid, s["id"], body.tags, body.scope) if body.tags else s


@router.post("/api/ws/{wid}/skills/upload")
async def upload_library_skill(wid: str, request: Request, name: str = "", scope: str = "workspace"):
    return agents.put_skill(wid, "", name, await _sent(request), scope=scope)


@router.post("/api/ws/{wid}/skills/{sid}/sync")
def sync_library_skill(wid: str, sid: str, scope: str = "workspace", force: bool = False):
    """Bring a skill up to the repo it came from now. `force` takes upstream's version over the owner's own edits."""
    from .. import skillsync
    folder = agents._skills_dir(wid, "", scope) / agents._known(sid)
    if not (folder / "SKILL.md").is_file():
        raise HTTPException(404, "no such skill")
    return {"result": skillsync.sync(folder, force)}


@router.delete("/api/ws/{wid}/skills/{sid}")
def remove_library_skill(wid: str, sid: str, scope: str = "workspace"):
    agents.remove_skill(wid, "", sid, scope)
    return {"ok": True}
