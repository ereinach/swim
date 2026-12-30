"""Threads: messages, turns, merging, uploads, history, projections and the dashboard."""
from __future__ import annotations


from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from .. import actions, agent, agents, backlog, branchoff, commands, dashboard, experiment, focus, goallink, guardian, h2h, habits, history, mail, noctambulist, office, permissions, projector, race, records, replan, reports, rewind, store, terminal, tidy
from .common import PORT, Text, fast

router = APIRouter()

class Message(BaseModel):
    text: str = ""
    files: list[str] = []  # upload ids
    now: bool = False  # sent "immediately": handed to the agent mid-turn, at its next tool call
    via: str = ""  # "zero": the owner wrote it from Zero's view of a thread Zero started in a project (_across)


class NewThread(BaseModel):
    text: str = ""
    parent: str | None = None
    files: list[str] = []
    model: str = ""
    effort: str = ""
    origin: str | None = None  # the thread of Zero whose agent starts this one, in another project
    agent: str | None = None  # the specialist it is with (agents.py); "" is Main; left out, a sub-thread keeps its parent's
    mail: str | None = None  # the mail conversation it is about (mail.py): archiving the thread archives it too
    voice: bool = False  # started from the Talk button: with nothing typed, it waits for the owner to say it
    background: bool | None = None  # only agents talk there (store.quiet); left out: so when an agent of this workspace starts it


class ThreadPatch(BaseModel):
    title: str | None = None
    archived: bool | None = None
    model: str | None = None  # "" goes back to the workspace's model
    effort: str | None = None  # "" lets Claude Code choose
    background: bool | None = None  # out of the owner's lists until it needs them (store.quiet), or back in them


class Pin(BaseModel):
    on: bool = True


class Keep(BaseModel):
    url: str = ""
    file: str = ""
    dir: bool = False
    title: str = ""


class Figure(BaseModel):
    svg: str
    title: str = ""


class LimitPatch(BaseModel):
    resume: bool | None = None  # carry on by itself once the limit resets
    awake: bool | None = None  # keep the computer awake until then (desktop app)


class Regenerate(BaseModel):
    model: str | None = None  # None keeps the thread's model; "" goes back to the workspace's


def _plan(t: dict, plans: dict | None = None) -> list[dict]:
    """A thread's plan: its task records, or what an older thread file still holds."""
    got = (records.plans(t["workspace"]) if plans is None else plans).get(t["id"])
    return got if got is not None else t.get("tasks", [])


def _asker(wid: str, request: Request) -> dict | None:
    """The thread of this workspace whose agent makes the call (its badge), or None: the owner, or Zero's agent from
    another workspace (signed FROM_ZERO)."""
    if getattr(request.state, "agent", None) != wid:
        return None
    try:
        return store.get_thread(wid, request.state.thread)
    except (KeyError, AttributeError):
        return None


def _signed(asker: dict) -> tuple[str, dict]:
    """Who an agent's message is signed with, and where it comes from: its own name, never You (agent._said)."""
    return agent.who(asker), {"from_thread": asker["id"]}


def summary(t: dict, plans: dict | None = None, unmerged: set | None = None, focused: dict | None = None) -> dict:
    last = t["messages"][-1] if t["messages"] else None
    plan = _plan(t, plans)
    done = sum(1 for k in plan if k["status"] == "done")
    return {
        "id": t["id"], "title": t["title"], "updated": t["updated"],
        "unread": t["unread"], "needs_you": t["needs_you"], "why": t.get("why", ""), "archived": t["archived"],
        "running": agent.running(t), "activity": t.get("activity", ""),
        "from": agent.named(t["workspace"], last["who"]) if last else "", "agent": bool(last and last["role"] == "agent"),
        "who": agent.who(t),  # the agent the thread is with: Main, or a specialist
        "preview": " ".join(last["text"].split())[:200] if last else "",
        "tasks_done": done, "tasks_total": len(plan),
        "parent": t.get("parent"),
        "background": bool(t.get("background")),  # only agents talk there: listed under its parent, unless it needs the owner (store.quiet)
        "approval": next((a["tool"] for a in permissions.pending(t)), ""),
        "context": t.get("context"),  # how much of the model's context the session fills
        "messages": t.get("count", len(t["messages"])),  # a head (store.thread_heads) keeps only the last
        "tight": ("" if agent.running(t) or not t.get("tight") else "load" if "load" in t["tight"] else "memory"),  # its turn waits for the machine's memory or processor (ram.py)
        "later": bool(t.get("later")),  # sent with !!later: it waits for the window to have room
        "queued": bool(t.get("queued")),  # automated, waiting for the ones before it (waitline.py)
        "suggest_archive": t.get("suggest_archive") or "",  # the agent, or Tidy at night, says it looks finished
        "artefacts": len(projector.artefacts(t)),  # what the owner or the agent pinned: the thread's central pieces
        "projections": len({p["title"] for p in t.get("projections") or []}),  # as the projector counts them: the last under each title
        "unmerged": t["id"] in (unmerged or ()),  # its branch holds work waiting to be merged
        "archives_in": noctambulist.archives_in(t, unmerged),  # resolved: the days before Noctambulist archives it, or None
        "focus": (focused or {}).get(t["id"], ""),  # why it is in focus (focus.py), or ""
        "reply_ready": h2h.waiting(t),  # a reply Swim prepared by itself waits on its card (h2h.py)
        "nightly": t["title"] == noctambulist.TITLE and not t.get("named"),  # Noctambulist's own: never "For you" (inbox.js)
    }


def _there(link: dict, known: dict, heads: dict) -> dict | None:
    """A thread Zero started in a project, as a row or a card of Zero shows it: its summary as its own project's
    lists give it, and which project it is in. None when the project or the thread is gone."""
    ws = known.get(link["workspace"])
    if not ws:
        return None
    if ws["id"] not in heads:
        heads[ws["id"]] = {h["id"]: h for h in store.thread_heads(ws["id"], shared=True)}  # only read
        heads["plans", ws["id"]] = records.plans(ws["id"])  # once per project, not per thread: it reads every task there
        heads["waiting", ws["id"]] = store.unmerged(ws["id"], [h for h in heads[ws["id"]].values() if h.get("origin")])  # the same
    head = heads[ws["id"]].get(link["id"])
    if not head:
        return None
    waiting = heads["waiting", ws["id"]] if head.get("origin") else store.unmerged(ws["id"], [head])
    return {**summary(head, heads["plans", ws["id"]], waiting), "created": head["created"], "workspace": ws["id"], "num": ws["num"], "name": ws["name"], "colour": ws.get("colour")}


def _across(t: dict) -> dict:
    """The links of Zero's power to start work anywhere: on a thread of Zero, the threads it started
    in other projects, each with how it is going (the page draws them as cards, `web/across.js`); on one of those,
    the thread of Zero it came from. One that is gone is left out."""
    out = {}
    if t.get("origin"):
        try:
            source = store.get_thread("zero", t["origin"])
            out["origin_thread"] = {"id": source["id"], "title": source["title"]}
        except KeyError:
            out["origin_thread"] = None
    if t.get("started"):
        known, heads = {w["id"]: w for w in store.workspaces()}, {}
        out["started"] = [x for x in (_there(link, known, heads) for link in t["started"]) if x]
    return out


def _listed(rows: list[dict], wid: str) -> list[dict]:
    """Each row with the goal of the owner's list it works toward (`goal`, its words), or `side`: today has a list and
    the thread is not on it, so Home leaves it in Threads (goallink.py). A row of Zero kept in a project is asked there."""
    on: dict[str, dict | None] = {}
    for r in rows:
        w = (r.get("across") or {}).get("workspace") or wid
        if w not in on:
            try:
                on[w] = goallink.listed(w)
            except Exception:  # the day cannot be read: Home shows what waits on the owner, as with no list
                on[w] = None
        r["goal"] = (on[w] or {}).get(r["id"], "")
        r["side"] = on[w] is not None and r["id"] not in on[w]
    return rows


def _delegated(archived: bool) -> list[dict]:
    """The threads Zero started in the projects, for Zero's own lists: each is stored in its project and nowhere else,
    and shows in Zero too, under the thread of Zero it came from (`parent`), saying where it is (`across`)."""
    known, heads, out = {w["id"]: w for w in store.workspaces()}, {}, []
    for wid in known:
        if wid == "zero":
            continue
        for h in store.thread_heads(wid, shared=True):  # only read
            if h.get("origin") and h["archived"] == archived:
                row = _there({"workspace": wid, "id": h["id"]}, known, heads)
                out.append({**row, "parent": h["origin"], "across": {k: row[k] for k in ("workspace", "num", "name", "colour")}})
    return out


def _for_goal(wid: str, t: dict) -> dict | None:
    try:
        return goallink.of(wid, t)
    except Exception:
        return None


def full(t: dict) -> dict:
    """A thread with its branch state, its parent and its sub-threads."""
    wid, link = t["workspace"], lambda x: {"id": x["id"], "title": x["title"]}
    # only ids, titles and parents are read: the heads, not every conversation copied whole (130 ms at 360 threads)
    others = store.thread_heads(wid, shared=True) if t.get("parent") or t.get("branch") else []
    t = {**t, "messages": [{**m, "who": agent.named(wid, m["who"])} if m.get("who") in (agent.AGENT, "Main in Zero") else m
                           for m in t["messages"]]}
    about = {}
    if t.get("mail"):  # a thread about a mail conversation: who it is with, for the phone's top bar
        try:
            about = {"mail_with": mail.correspondent(wid, t["mail"])}
        except Exception:  # the mailbox's copy cannot be read: the thread shows all the same
            about = {}
    work = store.work(wid, t)
    held = {t["id"]} if work and work.get("ahead") else set()  # its work not merged: Noctambulist leaves it
    return {**t, **about, "tasks": _plan(t), "running": agent.running(t), "who": agent.who(t), "work": work, **_across(t),
            "archives_in": noctambulist.archives_in(t, held), "for_goal": _for_goal(wid, t),
            "parent_thread": next((link(x) for x in others if x["id"] == t.get("parent")), None),
            "children": [link(x) for x in reversed(others) if x.get("parent") == t["id"]]}


def _hit(t: dict, words: list[str]) -> str | None:
    """Where a thread holds every word searched, in its title or what was said: the passage to show, "" for the title alone,
    None when it does not."""
    texts = [m.get("text") or "" for m in t["messages"]]
    if not all(w in (t["title"] + "\n" + "\n".join(texts)).lower() for w in words):
        return None
    if all(w in t["title"].lower() for w in words):
        return ""
    for text in reversed(texts):  # the latest passage that names a word missing from the title
        low = text.lower()
        i = min((low.find(w) for w in words if w in low and w not in t["title"].lower()), default=-1)
        if i >= 0:
            flat = " ".join(text[max(0, i - 40):i + 80].split())
            return ("…" if i > 40 else "") + flat + ("…" if i + 80 < len(text) else "")
    return ""


@router.get("/api/ws/{wid}/threads")
def threads(wid: str, archived: bool = False, q: str = ""):
    """The workspace's threads, newest first. A search (`q`) looks through every thread, archived or not, by its title
    and its messages; each row then says where it matched (`hit`)."""
    with store.one_look():  # each repo's branches looked at once for the whole list
        return _threads(wid, archived, q)


def _threads(wid: str, archived: bool, q: str):
    words = q.lower().split()
    plans, every = records.plans(wid), store.list_threads(wid) if words else store.thread_heads(wid)  # a search reads the messages
    waiting, focused = store.unmerged(wid, every), focus.picked(wid)
    if not words:
        rows = [summary(t, plans, waiting, focused) for t in every if t["archived"] == archived and not (t.get("quick") and not archived) and not t.get("hidden")]
        if wid == "zero":  # what Zero started in the projects shows here too
            rows = sorted(rows + _delegated(archived), key=lambda r: r["updated"], reverse=True)
        return fast(rows if archived else _listed(rows, wid))
    return fast([{**summary(t, plans, waiting, focused), "hit": hit} for t in every if not t.get("hidden") and (hit := _hit(t, words)) is not None])


def _files(wid: str, ids: list[str]) -> list[dict]:
    return [store.get_upload(wid, uid) for uid in dict.fromkeys(ids)]


@router.post("/api/ws/{wid}/threads")
def new_thread(wid: str, body: NewThread, request: Request):
    files = _files(wid, body.files)
    text, cmds = commands.parse(body.text)
    empty = body.voice and not text and not files
    if not text and not files and not empty:
        raise ValueError("empty message")
    if body.effort and body.effort not in agent.EFFORTS:
        raise ValueError("unknown effort")
    aid = body.agent
    if aid is None:  # a sub-thread is with the agent of the thread it comes from
        aid = (store.get_thread(wid, body.parent).get("agent_id") or "") if body.parent else ""
    aid = "" if aid.strip().lower() == "main" else aid.strip()
    if aid:
        agents.get(wid, aid)  # KeyError if there is no such agent here
    if body.mail:
        mail.conversation(wid, body.mail, read=False)  # KeyError if there is no such conversation here
    modes = _modes(wid, text, cmds, body.model.strip())  # !!race and !!experiment, checked before anything is kept
    asker = _asker(wid, request)  # an agent of this workspace starts it: signed with its name, in the background by default
    signed = {"who": agent.FROM_ZERO, "origin": body.origin} if body.origin else {"who": _signed(asker)[0]} if asker else {}
    t = store.create_thread(wid, text, body.parent, files, body.model.strip(), body.effort, agent_id=aid, mail=body.mail or "", empty=empty,
                            background=bool(asker) if body.background is None else body.background, **signed)
    if asker and t["messages"]:
        with store.lock:
            t = store.get_thread(wid, t["id"])
            t["messages"][0].update(_signed(asker)[1])
            store.save_thread(t)
    if empty:  # the first message comes from the voice session (ask_main), which starts the agent
        return full(t)
    habits.happened(wid, "thread.started", text, t["id"])
    return full(_send(wid, t, cmds, go=commands.given(text, cmds, getattr(request.state, "agent", None)), soon=True, modes=modes))


def _modes(wid: str, text: str, cmds: list[str], model: str = "") -> dict | None:
    """What !!race and !!experiment say in a message (race.py, experiment.py), checked before the message is kept: a race
    of one is refused with why. The brief, the entrants, the most tries and the measure when the owner gave it."""
    if "race" not in cmds and "experiment" not in cmds:
        return None
    brief, found = race.entrants(text, model) if "race" in cmds else (text, [])
    if "race" in cmds:
        race.check(found)
    goal, budget, cfg = experiment.given(brief) if "experiment" in cmds else (brief, None, None)
    out = {"brief": goal, "found": found, "budget": budget, "cfg": cfg, "experiment": "experiment" in cmds}
    if found:
        out["estimate"] = race.estimate(wid, len(found))
    return out


def _send(wid: str, t: dict, cmds: list[str], now: bool = False, go: bool = False, soon: bool = False, modes: dict | None = None) -> dict:
    """Start the agent on the message just added, or, with !!later, leave it for the window to have room.

    While the agent works, the message waits for the turn to end (the queue), unless it is sent `now`.
    `soon`: the agent starts in the background (agent.start_soon) and the thread is answered at once.
    """
    with store.lock:
        t = store.get_thread(wid, t["id"])
        if cmds:
            t["messages"][-1]["commands"] = cmds
            t["messages"][-1]["off"] = [n for n in cmds if n in commands.off(wid)] or None
        if now:
            t["messages"][-1]["now"] = True
        if go:  # the owner lifted the approvals of the turn this message starts (commands.given)
            t["messages"][-1]["go"] = True
        t["later"] = store.now() if "later" in cmds else None
        if "local" in cmds and "local" not in (t["messages"][-1].get("off") or []):  # until !!server (commands.py)
            t["local"] = store.now()
        if "server" in cmds:
            t.pop("local", None)
        held = measure = False
        if modes and modes["found"]:  # !!race: nothing starts before the owner's go-ahead on the card (race.py)
            race.ask(t, modes["brief"], modes["found"], {"budget": modes["budget"], "cfg": modes["cfg"]} if modes["experiment"] else None,
                     modes["estimate"])
            t["messages"][-1].pop("pending", None)
            held = True
        elif modes and modes["experiment"]:  # !!experiment: the agent proposes the measure, or Swim takes the baseline first
            experiment.begin(t, modes["brief"], modes["budget"], modes["cfg"])
            measure = bool(modes["cfg"])
        elif (t.get("experiment") or {}).get("state") == "running" and t["messages"][-1].get("who") == "You":
            t["experiment"].update(state="paused", why="You wrote in the thread: the loop waits for you. Resume when you are done.")
        store.save_thread(t)
    if held:
        return t
    if measure:  # the baseline is measured, then the turn starts with the owner's message (experiment.py)
        return experiment.start(wid, t["id"], PORT)
    if t["later"]:
        return t
    if soon:  # a new thread: opening its Composio session, its worktree and its prompt took seconds before the page saw it;
        agent.start_soon(wid, t["id"], PORT)  # the page shows its message now, and the agent at work at the pulse that follows
        return t
    return agent.start(wid, t["id"], PORT)


@router.get("/api/ws/{wid}/threads/{tid}")
def thread(wid: str, tid: str):
    t = store.get_thread(wid, tid)
    if t["unread"]:
        t = store.update_thread(wid, tid, unread=False)
    return fast(full(t))


@router.post("/api/ws/{wid}/threads/{tid}/messages")
def reply(wid: str, tid: str, body: Message, request: Request):
    files = _files(wid, body.files)
    text, cmds = commands.parse(body.text)
    if not text and not files and not cmds:
        raise ValueError("empty message")
    zero = getattr(request.state, "agent", None) == "zero" and wid != "zero"  # Zero's agent, posting for the owner in a project
    # The owner's own words, written from Zero's view of a thread Zero started here: the project's view signs them Zero's.
    via = body.via == "zero" and not getattr(request.state, "agent", None) and bool(store.get_thread(wid, tid).get("origin"))
    asker = _asker(wid, request)  # an agent of this workspace reporting here (to its parent thread): signed with its name
    who, extra = _signed(asker) if asker else (agent.FROM_ZERO if zero else "You", {"via": "zero"} if via else None)
    here = store.get_thread(wid, tid)
    if asker and (asker.get("racer") or {}).get("race") == tid:
        raise HTTPException(403, "an entrant of a race does not post to the race's thread")
    modes = _modes(wid, text, cmds, here.get("model") or "")
    t = store.add_message(wid, tid, who, "user", text, pending=True, files=files, extra=extra)
    habits.happened(wid, "thread.replied", text, tid)
    return full(_send(wid, t, cmds, body.now, go=commands.given(text, cmds, getattr(request.state, "agent", None)), modes=modes))


@router.post("/api/ws/{wid}/threads/{tid}/branch")
def branch(wid: str, tid: str, body: Message, request: Request):
    """The owner's message starts a sub-thread that carries this conversation over (Cmd+Shift, branchoff.py)."""
    files = _files(wid, body.files)
    text, cmds = commands.parse(body.text)
    if not text and not files:
        raise ValueError("empty message")
    t = branchoff.branch_off(wid, tid, text, files, PORT, cmds,
                             go=commands.given(text, cmds, getattr(request.state, "agent", None)))
    habits.happened(wid, "thread.started", text, t["id"])
    return full(t)


@router.delete("/api/ws/{wid}/threads/{tid}/messages/{i}")
def unqueue(wid: str, tid: str, i: int):
    """A message still in the queue, taken back by the owner: it leaves the thread, and its text goes back to the box."""
    with store.lock:
        t = store.get_thread(wid, tid)
        _queued(t, i)  # still queued, with no reply after it (blocks point at messages by index)
        m = t["messages"].pop(i)
        if t.get("run"):  # the indexes of messages the turn took in, past the one removed
            t["run"]["sent"] = [j - (j > i) for j in t["run"].get("sent", [])]
        store.save_thread(t)
    text = " ".join([*("!!" + c for c in m.get("commands", [])), m.get("text", "")]).strip()
    return {"text": text, "thread": full(t)}


@router.post("/api/ws/{wid}/threads/{tid}/messages/{i}/delete")
def delete_message(wid: str, tid: str, i: int, request: Request):
    """The last message the owner sent, deleted: it leaves with the reply to it, the conversation back to before it
    (rewind.py). A turn still working on it is stopped first."""
    _owner(request)
    got = rewind.take_back(wid, tid, i, PORT)
    return {"text": got["text"], "thread": full(got["thread"])}


def _owner(request: Request) -> None:
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner takes back, edits or forks a message")


@router.put("/api/ws/{wid}/threads/{tid}/messages/{i}")
def edit_message(wid: str, tid: str, i: int, body: Text, request: Request):
    """The owner's last message, changed and sent again: the reply to it goes, the conversation back to before it."""
    _owner(request)
    return full(rewind.take_back(wid, tid, i, PORT, body.text)["thread"])


@router.post("/api/ws/{wid}/threads/{tid}/messages/{i}/fork")
def fork_message(wid: str, tid: str, i: int, body: Text, request: Request):
    """Any message the owner wrote, as it is or changed, starts a sub-thread that knows the conversation before it."""
    _owner(request)
    t = rewind.fork(wid, tid, i, PORT, body.text or None)
    habits.happened(wid, "thread.started", t["messages"][0]["text"], t["id"])
    return full(t)


def _queued(t: dict, i: int) -> dict:
    ms = t["messages"]
    if not (0 <= i < len(ms)) or not ms[i].get("pending") or any(m["role"] != "user" for m in ms[i + 1:]):
        raise HTTPException(409, "This message has already been sent.")
    return ms[i]


@router.post("/api/ws/{wid}/threads/{tid}/messages/{i}/now")
def queued_now(wid: str, tid: str, i: int):
    """A message in the queue, sent now: the agent takes it in after its next tool call, as one sent "immediately"."""
    with store.lock:
        t = store.get_thread(wid, tid)
        _queued(t, i)["now"] = True
        store.save_thread(t)
    return full(t)


class Move(BaseModel):
    to: int


@router.post("/api/ws/{wid}/threads/{tid}/messages/{i}/move")
def queued_move(wid: str, tid: str, i: int, body: Move):
    """A message in the queue, moved to another place in it: the queue goes to the agent in its order."""
    with store.lock:
        t = store.get_thread(wid, tid)
        lo, hi = sorted((i, body.to))
        for j in range(lo, hi + 1):  # only among queued messages, so the turn's sent indexes stay true
            _queued(t, j)
        t["messages"].insert(body.to, t["messages"].pop(i))
        store.save_thread(t)
    return full(t)


@router.post("/api/ws/{wid}/threads/{tid}/news")
def news(wid: str, tid: str):
    """What the owner sent "immediately" during the turn, for the agent's hook (gate.py news) to hand it."""
    return {"text": agent.urgent(wid, tid)}


@router.post("/api/ws/{wid}/threads/{tid}/start")
def start_now(wid: str, tid: str):
    """A thread left for later or waiting in line (waitline.py) or for memory (ram.py), started now."""
    store.update_thread(wid, tid, later=None)
    return full(agent.start(wid, tid, PORT, now=True))


@router.patch("/api/ws/{wid}/threads/{tid}/limit")
def patch_limit(wid: str, tid: str, body: LimitPatch):
    return full(agent.set_limit(wid, tid, body.resume, body.awake))


@router.post("/api/ws/{wid}/threads/{tid}/limit/now")
def limit_now(wid: str, tid: str):
    """Try again now, without waiting for the announced reset."""
    return full(agent.carry_on(wid, tid, PORT))


@router.post("/api/ws/{wid}/threads/{tid}/retry")
def retry_now(wid: str, tid: str):
    """Try the turn that stopped on an error again."""
    return full(agent.retry(wid, tid, PORT))


class CompactBody(BaseModel):
    focus: str = ""


@router.post("/api/ws/{wid}/threads/{tid}/compact")
def compact_thread(wid: str, tid: str, body: CompactBody | None = None):
    """Compact the conversation in place (Claude Code's /compact), keeping what `focus` names."""
    return full(agent.compact(wid, tid, PORT, body.focus if body else ""))


@router.post("/api/ws/{wid}/threads/{tid}/fresh")
def fresh_thread(wid: str, tid: str):
    """Carry the work on in a sub-thread with a fresh context. Returns the new thread."""
    return full(agent.fresh(wid, tid, PORT))


@router.get("/api/ws/{wid}/threads/{tid}/diff")
def thread_diff(wid: str, tid: str, since: str, to: str, path: str):
    """One file's changes in one turn of the thread (the files-changed card)."""
    return {"diff": store.diff(wid, store.get_thread(wid, tid), since, to, path)}


@router.get("/api/awake")
def awake():
    """Whether the desktop app should keep the computer awake: a thread waits for its limit and asked for it."""
    return {"awake": bool(agent.waiting(awake=True))}


@router.get("/api/commands")
def command_list(ws: str = ""):
    """The `!!` commands a message can hold, for the chat to complete them. With `ws`, the ones switched off there say why."""
    off = commands.off(ws) if ws else {}
    return [{k: c[k] for k in ("name", "about")} | {"aliases": c.get("aliases", []), "off": off.get(c["name"], "")} for c in commands.COMMANDS]


@router.post("/api/ws/{wid}/uploads")
async def upload(wid: str, request: Request, name: str = ""):
    """A document pasted or dropped into the chat, sent as the raw body. It is attached on send."""
    store.workspace(wid)
    if int(request.headers.get("content-length") or 0) > store.UPLOAD_MAX:
        raise ValueError(f"a file is at most {store.UPLOAD_MAX // (1024 * 1024)} MB")
    return store.save_upload(wid, name, await request.body(), request.headers.get("content-type", ""))


@router.get("/api/ws/{wid}/uploads/{uid}")
def uploaded(wid: str, uid: str, view: bool = False):
    p = store.upload_path(wid, uid)
    if view:  # a spreadsheet or a Word document, read as data for the page (office.py)
        return office.view(p)
    # Opened in the browser, a file runs nothing: it could be a page that calls this API. A PDF is the exception,
    # as for projections: a browser's PDF reader does not open in a sandbox.
    safe = {} if p.suffix.lower() == ".pdf" else {"Content-Security-Policy": "sandbox"}
    return FileResponse(p, filename=p.name, content_disposition_type="inline",
                        headers=safe | {"X-Content-Type-Options": "nosniff"})


class Later(BaseModel):
    message: int
    item: int | None = None  # None: every item not added yet that needs no choice
    do: str = ""  # "add", "amend" (the task it names, or `into`), or "now" (the thread does it next), or "ignore"; "" does what the item says
    into: str = ""  # the task to amend, for an item that looks like one


@router.post("/api/ws/{wid}/threads/{tid}/later")
def add_later(wid: str, tid: str, body: Later):
    """Put what a reply set aside for later (its later block) in the backlog, linked to the thread it came from."""
    if body.do == "now":
        return _later_now(wid, tid, body)
    if body.do == "ignore":
        return _later_ignore(wid, tid, body)
    with store.lock:
        t = store.get_thread(wid, tid)
        m = next((x for x in t["messages"] if x["id"] == body.message and x.get("later")), None)
        if m is None:
            raise KeyError(body.message)
        picked = range(len(m["later"])) if body.item is None else [body.item]
        top = [r for r in records.find(wid, "task") if not r["fields"]["plan"] and not r["fields"]["parent"]]
        order = max((r["fields"]["order"] for r in top), default=0)
        for n in picked:
            it = m["later"][n]
            if it.get("task") or it.get("ignored"):
                continue
            into = body.into or (it.get("amend") or {}).get("id", "")
            if body.do == "amend" or (not body.do and it.get("amend")):
                if not into:
                    raise ValueError("amend: which task")
                it["task"], it["amended"] = backlog.amend(wid, into, it, t["title"])["id"], True
                continue
            if body.item is None and it.get("similar"):
                continue  # it looks like a task there: the owner chooses, one by one
            order += 1
            it["task"] = records.create(wid, "task", {"title": it["title"], "note": it["note"], "origin": tid, "order": order},
                                        by="you", commit=False)["id"]
        store.save_thread(t)
    store.commit(wid, f"Backlog: from {t['title']}")
    return full(t)


class Unplan(BaseModel):
    message: int
    step: str


@router.post("/api/ws/{wid}/threads/{tid}/replan/undo")
def undo_replan(wid: str, tid: str, body: Unplan):
    """Put a step the plan check ticked (replan.py) back as it was."""
    try:
        replan.undo(wid, tid, body.message, body.step)
    except (KeyError, StopIteration):
        raise HTTPException(404, "That step was not ticked by the plan check.")
    return full(store.get_thread(wid, tid))


def _later_ignore(wid: str, tid: str, body: Later) -> dict:
    """An item of a later block the owner does not want: it stays on the card, marked ignored, and is never added."""
    with store.lock:
        t = store.get_thread(wid, tid)
        m = next((x for x in t["messages"] if x["id"] == body.message and x.get("later")), None)
        if m is None or body.item is None:
            raise KeyError(body.message)
        m["later"][body.item]["ignored"] = True
        store.save_thread(t)
    return full(t)


def _later_now(wid: str, tid: str, body: Later) -> dict:
    """An item of a later block, done now after all: the thread is asked for it, as if the owner had typed it."""
    with store.lock:
        t = store.get_thread(wid, tid)
        m = next((x for x in t["messages"] if x["id"] == body.message and x.get("later")), None)
        if m is None or body.item is None:
            raise KeyError(body.message)
        it = m["later"][body.item]
        it["now"] = True
        store.save_thread(t)
    what = it["title"] or (it.get("amend") or {}).get("title", "")
    text = f"Do this now, rather than later: **{what}**" + (f": {it['note']}" if it["note"] else "") + "."
    if it.get("task") or it.get("amend"):
        text += f" It is task {it.get('task') or it['amend']['id']} in the backlog: set its thread to this one and its status as you go."
    t = store.add_message(wid, tid, "You", "user", text, pending=True)
    habits.happened(wid, "thread.replied", text, tid)
    return full(_send(wid, t, []))


class ActionAnswer(BaseModel):
    message: int
    item: int | None = None  # None: every action not applied yet
    kind: str | None = None  # with no item: only the actions of this kind (a group of the card)
    skip: bool = False


@router.post("/api/ws/{wid}/threads/{tid}/actions")
def apply_actions(wid: str, tid: str, body: ActionAnswer, request: Request):
    """Apply what a reply put to the owner in its actions block, or leave one undone. The owner's click only: an
    action is applied as theirs, so an agent cannot apply the change it proposed."""
    if getattr(request.state, "agent", None):
        raise ValueError("only the owner applies an action")
    if body.skip and body.item is not None:
        return full(actions.skip(wid, tid, body.message, body.item))
    return full(actions.apply(wid, tid, body.message, body.item, body.kind))


class HabitAnswer(BaseModel):
    message: int
    item: int
    do: str  # add or dismiss


@router.post("/api/ws/{wid}/threads/{tid}/habit")
def answer_habit(wid: str, tid: str, body: HabitAnswer, request: Request):
    """The owner adds a habit an agent proposed in a reply, or dismisses it. An agent cannot add its own."""
    if getattr(request.state, "agent", None):
        raise ValueError("only the owner adds a habit")
    return full(habits.decide(wid, tid, body.message, body.item, body.do))


@router.get("/api/habits/actions")
def habit_actions():
    """What a habit can listen to, and the habits Swim suggests."""
    return {"actions": habits.ACTIONS, "suggested": habits.SUGGESTED}


class Did(BaseModel):
    tool: str
    command: str = ""


@router.post("/api/ws/{wid}/threads/{tid}/did")
def did(wid: str, tid: str, body: Did, request: Request):
    """What the thread's agent just ran (gate.py, after a shell command): an action habits may listen to."""
    shown = request.headers.get("x-swim-agent")
    if not shown or permissions.holder(shown) != (wid, tid):
        raise ValueError("only the thread's own agent says what it ran")
    return {"habits": habits.happened(wid, "command.run", body.command, tid)}


@router.post("/api/ws/{wid}/threads/{tid}/stop")
def stop(wid: str, tid: str):
    agent.stop(wid, tid)
    return {"ok": True}


@router.post("/api/ws/{wid}/threads/{tid}/regenerate")
def regenerate(wid: str, tid: str, body: Regenerate):
    """Have the thread's last reply written again, on another model if one is given."""
    return full(agent.regenerate(wid, tid, body.model, PORT))


@router.get("/api/ws/{wid}/branches")
def branches(wid: str):
    return {"branches": store.branches(wid), "git": store.git_info(store.workspace(wid)["path"])}


@router.post("/api/ws/{wid}/branch")
def switch_branch(wid: str, body: Text, request: Request):
    """The owner switches the workspace folder to another branch, from the bar. Agents may not: the folder is the owner's."""
    if request.headers.get("x-swim-agent"):
        raise HTTPException(403, "only the owner switches the folder's branch")
    return {"git": store.switch_branch(wid, body.text)}


@router.post("/api/ws/{wid}/branch/{op}")
def sync_branch(wid: str, op: str, request: Request):
    """The owner pulls or pushes the workspace folder's branch, from the bar. Agents may not."""
    if request.headers.get("x-swim-agent"):
        raise HTTPException(403, "only the owner pulls or pushes the folder's branch")
    info = store.sync_branch(wid, op)
    if op == "push":  # its text is the branch pushed: a habit may match `^main$`
        habits.happened(wid, "branch.pushed", (info or {}).get("branch") or "")
    return {"git": info}


@router.post("/api/ws/{wid}/threads/{tid}/merge")
def merge(wid: str, tid: str, request: Request):
    """Merge the thread's branch into its parent thread's branch, or into the workspace folder.
    An agent merges without asking (gate.py): its own thread while it works, or a sub-thread of its own into it. A merge
    that conflicts changes nothing (store.merge). A merge into a parent thread whose agent is mid-turn is held
    (`merge_held`) and made when that turn ends (agent.merge_held), never under a running agent."""
    t = store.get_thread(wid, tid)
    parent = store.get_thread(wid, t["parent"]) if t.get("parent") else None
    shown = request.headers.get("x-swim-agent")
    held = permissions.holder(shown) if shown else None
    own, into_own = held == (wid, tid), bool(parent) and held == (wid, parent["id"])
    if shown and not (own or into_own):
        raise HTTPException(403, "an agent merges its own thread, or a sub-thread of its own")
    if shown and t.get("racer"):
        raise HTTPException(403, "an entrant of a race is merged by the owner's pick, never by an agent (race.py)")
    if agent.running(t) and not own:
        raise ValueError("Main is still working here. Merge when it has finished.")
    if parent and parent.get("branch") and agent.running(parent) and not into_own:
        store.update_thread(wid, tid, merge_held=store.now())
        return {**full(store.get_thread(wid, tid)), "held": True}
    merged = store.merge(wid, tid)
    habits.happened(wid, "thread.merged", merged["title"], tid)
    return full(store.get_thread(wid, tid))


class GoalLink(BaseModel):
    task: str = ""
    week: str = ""
    none: bool = False  # a side quest: off the list, whatever a task says
    clear: bool = False  # nothing said: back to what its tasks say


@router.put("/api/ws/{wid}/threads/{tid}/goal")
def thread_goal(wid: str, tid: str, body: GoalLink, request: Request):
    """The owner says which goal of their list a thread is for (goallink.py). Theirs only."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner says which goal a thread is for")
    goal = None if body.clear else {} if body.none else {k: v for k, v in (("task", body.task), ("week", body.week)) if v}
    return full(goallink.link(wid, tid, goal, goallink.YOU))


@router.patch("/api/ws/{wid}/threads/{tid}")
def patch_thread(wid: str, tid: str, body: ThreadPatch, request: Request):
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    if "title" in changes and not changes["title"].strip():
        raise ValueError("empty title")
    if "model" in changes:
        changes["model"] = changes["model"].strip()
        if store.get_thread(wid, tid).get("fix") and reports.fix_model(changes["model"]) != changes["model"]:
            raise ValueError("A fix of Swim runs on Opus 5.5 or Fable 5.2 only.")
    if changes.get("effort") and changes["effort"] not in agent.EFFORTS:
        raise ValueError("unknown effort")
    t = store.update_thread(wid, tid, **changes)
    store.commit(wid, f"Update thread: {t['title']}")
    if changes.get("archived"):
        tidy.archived(wid, tid)  # its entry in the history, the habits, its worktree and branch given back
        t = store.get_thread(wid, tid)
        if t.get("mail") and not getattr(request.state, "agent", None):  # the owner's archive only: it acts on their mailbox
            try:
                if not mail.conversation(wid, t["mail"], read=False)["archived"]:
                    mail.archive(wid, t["mail"])
            except KeyError:  # the email is older than the mail Swim keeps
                pass
            except mail.Error as exc:  # the thread is archived all the same; the page says what the mailbox answered
                return {**full(t), "mail_error": str(exc)}
    return full(t)


@router.post("/api/ws/{wid}/threads/{tid}/keep")
def keep_thread(wid: str, tid: str, request: Request):
    """The owner's Keep: Noctambulist does not archive the thread by itself until something is said in it again."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "Only the owner keeps a thread.")
    t = noctambulist.keep(wid, tid)
    store.commit(wid, f"Keep thread: {t['title']}")
    return full(t)


@router.delete("/api/ws/{wid}/threads/{tid}")
def delete_thread(wid: str, tid: str, request: Request):
    """The owner removes a thread and everything tied to it: its work not merged, its plan, its terminals, the agent's
    events it set there. A task of the backlog it worked on, or came up in, stays and forgets it."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "Only the owner deletes a thread.")
    t = store.get_thread(wid, tid)
    if agent.running(t):
        raise ValueError("Main is still working here. Stop it first.")
    for term in terminal.listing(wid):
        if term.get("thread") == tid:
            if term["running"]:
                terminal.stop(wid, term["id"])
            try:
                terminal.remove(wid, term["id"])
            except ValueError:  # still ending: the next sweep of terminals forgets it
                pass
    records.set_plan(wid, tid, [], "you")
    for r in records.find(wid, "task"):
        gone = {k: None for k in ("thread", "origin") if r["fields"].get(k) == tid}
        if gone:
            records.update(wid, "task", r["id"], gone, "you", commit=False)
    for e in records.find(wid, "event", thread=tid):
        records.remove(wid, "event", e["id"], "you", commit=False)
    store.delete_thread(wid, tid)
    store.commit(wid, f"Delete thread: {t['title']}")
    return {"ok": True}


@router.get("/api/ws/{wid}/dashboard")
def workspace_dashboard(wid: str, range: str = "today"):
    """The Dashboard tab: the time spent on each workspace over a period, and what each one holds. Zero's shows
    every workspace, another workspace's only itself."""
    return dashboard.overview(range, wid)


@router.post("/api/ws/{wid}/screen")
def screen_time(wid: str):
    """The web app, once a minute: the owner is here, on this workspace. Answers with what the guardian says."""
    dashboard.seen(wid)
    return {"ok": True, "guardian": guardian.check(wid)}


@router.get("/api/ws/{wid}/history")
def changelog(wid: str):
    """What the workspace's archived threads decided and did, newest first."""
    store.workspace(wid)
    return history.entries(wid)


@router.get("/api/ws/{wid}/history/overview")
def changelog_overview(wid: str):
    """History as the owner reads it: past days, weeks, months and years in a few lines, the entries inside."""
    store.workspace(wid)
    return history.overview(wid)


@router.post("/api/ws/{wid}/threads/{tid}/history")
def write_history(wid: str, tid: str):
    """Write the thread's entry again: after a failure, or because the owner wants a new one."""
    if not history.start(wid, tid, again=True):
        raise ValueError("Nothing to write: no agent answered in this thread, or its entry is being written.")
    return {"ok": True}
@router.get("/api/ws/{wid}/threads/{tid}/projections/{pid}")
def projection(wid: str, tid: str, pid: str, view: bool = False):
    """The file of a projection, for the projector. A page runs its own scripts and nothing of Swim's:
    sandboxed, it has no origin, so it cannot read this API (and no page can write to it: local_only).
    `view`: a spreadsheet or a Word document, read as data (office.py)."""
    p = projector.path(wid, tid, pid)
    if view:
        return office.view(p)
    kind, page = p.suffix.lower(), "sandbox allow-scripts allow-forms allow-modals allow-popups"
    box = {".html": page, ".htm": page, ".pdf": ""}.get(kind, "sandbox")  # a browser's PDF reader does not open in a sandbox
    if kind in (".html", ".htm"):   # with the script that lets the find bar search inside it
        return Response(projector.with_find(p.read_bytes()), media_type="text/html",
                        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": box, "Cache-Control": "no-store"})
    return FileResponse(p, filename=p.name, content_disposition_type="inline",
                        headers={"X-Content-Type-Options": "nosniff", **({"Content-Security-Policy": box} if box else {})})


@router.post("/api/ws/{wid}/threads/{tid}/figures")
def enlarge_figure(wid: str, tid: str, body: Figure):
    """A drawing of a reply, enlarged: kept as a projection, to open in the projector."""
    return projector.figure(wid, tid, body.svg, body.title)


@router.post("/api/ws/{wid}/threads/{tid}/projections/{pid}/promote")
def promote_projection(wid: str, tid: str, pid: str, request: Request):
    """The owner bookmarks a projection in the knowledge base (`bookmarks/`). An agent writes its own files there."""
    if getattr(request.state, "agent", None):
        raise HTTPException(403, "only the owner bookmarks from the projector")
    return projector.promote(wid, tid, pid)


@router.post("/api/ws/{wid}/threads/{tid}/projections/{pid}/pin")
def pin_projection(wid: str, tid: str, pid: str, body: Pin):
    """The owner pins a projection as an artefact of its thread, or unpins it."""
    return {"artefacts": projector.pin(wid, tid, pid, body.on)}


@router.post("/api/ws/{wid}/threads/{tid}/artefacts")
def keep_artefact(wid: str, tid: str, body: Keep):
    """The owner pins the site on screen in the browser, or a file opened from the conversation."""
    return projector.keep(wid, tid, body.url, body.file, body.dir, body.title)
