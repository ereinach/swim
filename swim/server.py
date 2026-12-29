"""HTTP API and static web app. Binds to 127.0.0.1, unless remote mode is asked for (remote.py).

The routes are in swim/routes/, one module per part of Swim; this file makes the app, guards every
request and serves the web app."""
from __future__ import annotations

import os
import sys
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from . import agent, agents, auth, books, calendars, calls, clock, commands, devproxy, directory, focus, history, legacy, mail, mailread, mailwatch, mailrules, mailsort, noctambulist, permissions, quick, ram, records, remote, rename, skillsync, store, tidy, weekly
from .routes import ROUTERS
from .routes.common import PORT, REPO, WEB

SLOW = 0.2  # seconds a route may take before the log says so
WAITS = {"/api/browser/next"}  # routes that wait for something to happen: never slow
# Extra Host names to accept, comma separated (the tailnet's name of this machine), or "*" for any.
HOSTS = {*remote.LOCAL_NAMES, *filter(None, os.environ.get("SWIM_HOSTS", "").split(","))}


def _warm() -> None:
    """Every workspace's thread list and tasks read once, in the background, as Swim starts: the owner's first click
    after a restart no longer waits for them (store.kept_folder keeps them from then on)."""
    for w in store.workspaces():
        try:
            store.thread_heads(w["id"])
            records.plans(w["id"])
        except Exception:  # a workspace that cannot be read is read when asked, and says why then
            pass
    if "PYTEST_CURRENT_TEST" in os.environ:
        return
    try:  # mail: the rules Zero once learned by itself are deleted, and the manifest it reads by is written
        gone = mailrules.purge()
        if gone:
            print(f"Mail: {gone} rules Zero had made by itself are deleted (mailread.py reads each mail instead).", flush=True)
        mailread.ensure()
        mailread.redo()
    except Exception as exc:
        print(f"Mail: {exc}", flush=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init(REPO)
    for why in rename.apply():  # slugs the owner changed, applied before anything else reads the workspaces
        print(f"Slug not renamed yet: {why}", flush=True)
    agents.seed_bundled()  # the skills Swim ships with, into Zero's library once
    if "PYTEST_CURRENT_TEST" not in os.environ:  # tests make their own agents, and call it themselves
        agents.seed_agents()  # and its specialists, into Zero's agents, ready to be hired
        try:
            agents.migrate()  # agents that still keep skills in their own folder give them to the library
        except Exception as e:  # a folder that cannot be moved keeps its skills; the agent still runs
            print(f"Skills not moved into the library: {e}", flush=True)
    permissions.fold_zero()  # Settings is Zero's Preferences: what Zero kept as its own goes to the global level
    threading.Thread(target=lambda: auth.peek(), daemon=True).start()
    agent.resume_all(PORT)
    working = any(agent.running(t) for w in store.workspaces() for t in store.list_threads(w["id"]))
    if legacy.tidy(working):  # the links left at the old places, once no agent works there
        print("Renamed to Swim: the links at the old places are gone.", flush=True)
    threading.Thread(target=_warm, daemon=True, name="warm").start()
    compacting = history.routine()  # past days, weeks, months and years of history, in a few lines each
    limits = agent.limit_routine(PORT)  # threads that carry on by themselves once a session limit resets
    later = commands.routine(PORT)  # threads sent with !!later, started when the window has room
    queueing = ram.routine(PORT)  # turns queued while the machine was short of memory, started when there is room
    ticking = clock.start(PORT)  # the calendar's events, fired when they come due
    mailsort.start()  # the Inbox sorted in a process of its own: it never holds the pages (mailsort.py)
    mailing = mail.routine()  # the mailboxes fetched every 15 minutes, sorted once a day
    watching = mailwatch.routine()  # a cheap look at each mailbox every minute, a fetch when mail came (mailwatch.py)
    reading = directory.routine()  # who the owner wrote to, for People: each mailbox read once a day
    hearing = calls.routine(PORT)  # recorded calls, brought to Zero every 15 minutes
    tidying = tidy.routine()  # each night, the threads that look finished are offered to be archived
    summing = weekly.routine()  # each person's week of exchanges, in a line or two in People
    focusing = focus.routine()  # every hour, what deserves the owner's attention in each workspace
    ranking = mailread.routine()  # every 10 minutes, the new mail read once: its kind, its workspaces, its panel
    night = noctambulist.routine(PORT)  # each night, resolved threads archived, new sources indexed, backlog and People tidied
    sweeping = quick.routine()  # the quick bar's conversations, archived five minutes after it closes
    calendaring = calendars.routine()  # the Calendar panel's outside calendars fetched, and its rules suggested once a day
    booking = books.routine()  # each morning, late invoices get their task and the period just ended its filing
    syncing = skillsync.routine()  # once a day, skills from a repo brought up to date with it
    yield
    if syncing:
        syncing.set()
    compacting.set()
    limits.set()
    later.set()
    queueing.set()
    if ticking:
        ticking.set()
    if mailing:
        mailing.set()
    if watching:
        watching.set()
    if reading:
        reading.set()
    if hearing:
        hearing.set()
    if tidying:
        tidying.set()
    if summing:
        summing.set()
    if focusing:
        focusing.set()
    if ranking:
        ranking.set()
    if night:
        night.set()
    if calendaring:
        calendaring.set()
    if booking:
        booking.set()
    sweeping.set()
    mailsort.stop()


app = FastAPI(title="Swim", lifespan=lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    """Agents here can run commands, so refuse anything a web page could forge.

    The Host check stops DNS rebinding. The custom header on writes forces a CORS
    preflight, which a foreign page cannot pass. A request from the network must be the owner's (remote.py).
    """
    host = remote.host_of(request.headers)
    if host not in HOSTS and "*" not in HOSTS:
        return JSONResponse({"detail": "local only"}, status_code=403)
    client = request.client.host if request.client else ""
    request.state.local = remote.is_local(client, request.headers)
    if not request.state.local:
        given = request.query_params.get("token")
        if given and request.method == "GET" and remote.good(given):  # the link `swim token` prints: kept as a cookie
            answer = RedirectResponse(request.url.path if not request.url.path.startswith("//") else "/", status_code=303)
            answer.set_cookie(remote.COOKIE, given, max_age=400 * 86400, httponly=True, samesite="lax",
                              secure=remote.secure(request.headers, request.url.scheme))
            return answer
        if not remote.owner(client, request.headers, request.cookies):
            if request.url.path.startswith("/api/"):
                return JSONResponse({"detail": "not signed in: run `swim token` on the server"}, status_code=401)
            return HTMLResponse(remote.REFUSED, status_code=401)
    if request.url.path == "/dev/off":
        return devproxy.off()
    dev = devproxy.target(app, request, WEB)  # a project's dev server on this machine, carried to the owner's screen
    if dev:
        if request.headers.get("x-swim-agent"):
            return JSONResponse({"detail": "the dev proxy is the owner's"}, status_code=403)
        return await devproxy.forward(request, *dev)
    if request.method not in ("GET", "HEAD") and request.headers.get("x-swim") != "1":
        return JSONResponse({"detail": "missing X-Swim header"}, status_code=403)
    refused = _compartment(request)
    if refused:
        return JSONResponse({"detail": refused}, status_code=403)
    began = time.monotonic()
    response = await call_next(request)
    _slow(request, time.monotonic() - began)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"  # the web app is edited live
    return response


def _slow(request: Request, took: float) -> None:
    """One line in the server's log for a route that took longer than SLOW: a page that drags is seen there first.
    What waits on purpose is left out: a terminal's stream, and the desktop app asking the pilot what to do next."""
    path = request.url.path
    if took >= SLOW and not path.endswith("/stream") and path not in WAITS:
        query = f"?{request.url.query}" if request.url.query else ""
        print(f"Slow: {request.method} {path}{query} took {took * 1000:.0f} ms", file=sys.stderr, flush=True)


@app.exception_handler(KeyError)
async def not_found(request: Request, exc: KeyError):
    return JSONResponse({"detail": "not found"}, status_code=404)


@app.exception_handler(store.MergeConflict)
async def merge_conflict(request: Request, exc: store.MergeConflict):
    """A merge that conflicts: 409, with the branch, so the page can offer to have Main fix it."""
    return JSONResponse({"detail": str(exc), "conflict": True, "into": exc.into}, status_code=409)


@app.exception_handler(ValueError)
async def bad_request(request: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


def _compartment(request: Request) -> str:
    """Keep an agent to its own workspace. Returns why the call is refused, or "".

    An agent shows its badge (permissions.badge) in `X-Swim-Agent`. On every route of a workspace,
    `/api/ws/<id>/…`, it is then let into its own only. Zero keeps its powers: its agent may read
    the other workspaces, start a thread in one, post in one of their threads and make a new workspace, nothing more. A call with no badge is the owner's.
    """
    shown = request.headers.get("x-swim-agent")
    if not shown:
        return ""
    try:
        home, tid = permissions.holder(shown)
    except PermissionError:
        return "unknown agent"
    request.state.agent, request.state.thread = home, tid  # the thread asking: a message it posts is signed by its agent
    parts = request.url.path.strip("/").split("/")
    if parts == ["api", "workspaces"] and request.method == "POST":
        return "" if home == "zero" else "only Zero's agent makes workspaces"
    if parts[1:2] in (["people"], ["interactions"]) and not store.people_on(home):
        return "the address book is switched off in this workspace's Preferences"
    if parts[:2] != ["api", "ws"] or len(parts) < 3 or parts[2] == home:
        return ""
    reads = request.method in ("GET", "HEAD")
    starts = request.method == "POST" and (parts[3:] == ["threads"] or (parts[3:4] == ["threads"] and parts[5:] == ["messages"]))
    if home == "zero" and quick.may_write(tid, request.method, parts):  # from the quick bar: a task or an event anywhere
        return ""
    return "" if home == "zero" and (reads or starts) else "an agent reaches its own workspace only"


for router in ROUTERS:
    app.include_router(router)
app.add_middleware(legacy.Headers)  # outermost: X-Swarmy read as X-Swim before the guard  # legacy-name


# ---------------------------------------------------------------- runtime

@app.post("/api/restart")
def restart():
    """Reload the backend code. Working agents are detached and keep going."""
    def later():
        time.sleep(0.3)
        mailsort.stop()  # the same process starts again: its workers would never see their server go, and stay for good
        os.execv(sys.executable, [sys.executable, "-m", "swim"])
    threading.Thread(target=later, daemon=True).start()
    return {"ok": True}


@app.websocket("/{path:path}")
async def dev_socket(websocket: WebSocket, path: str):
    """A project's WebSocket (hot reload) through the dev proxy. The middleware does not see it: the same guard here."""
    host = remote.host_of(websocket.headers)
    client = websocket.client.host if websocket.client else ""
    if (host not in HOSTS and "*" not in HOSTS) or not remote.owner(client, websocket.headers, websocket.cookies) \
            or websocket.headers.get("x-swim-agent"):
        await websocket.close(code=1008)
        return
    found = devproxy.split("/" + path)
    port = devproxy.port_of(websocket.cookies.get(devproxy.COOKIE))
    if found:
        await devproxy.tunnel(websocket, *found)
    elif port:
        await devproxy.tunnel(websocket, port, "/" + path)
    else:
        await websocket.close(code=1008)


@app.get("/{path:path}")
def web(path: str):
    if path == "api" or path.startswith("api/"):  # an API route this server does not have: say so, not the page
        raise HTTPException(404, "not found")
    target = (WEB / path).resolve()
    if path and target.is_file() and WEB in target.parents:
        return FileResponse(target)
    return FileResponse(WEB / "index.html")
