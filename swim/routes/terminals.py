"""Terminals, launch buttons and "Open in"."""
from __future__ import annotations

import asyncio
import base64

from fastapi import APIRouter, Request
from pydantic import BaseModel

from .. import apps, permissions, terminal, urls

router = APIRouter()

class NewTerminal(BaseModel):
    command: str = ""
    name: str | None = None
    thread: str | None = None
    folder: bool = False
    shell: bool = False


class TerminalInput(BaseModel):
    data: str = ""
    cols: int | None = None
    rows: int | None = None


class OpenIn(BaseModel):
    app: str
    thread: str | None = None


class Shortcut(BaseModel):
    command: str
    name: str | None = None
    folder: bool | None = None


class Launch(BaseModel):
    command: str  # of a saved shortcut
    thread: str | None = None


@router.post("/api/ws/{wid}/terminals")
def start_terminal(wid: str, body: NewTerminal):
    """Run a command from the root of the thread's worktree, or of the workspace folder."""
    return terminal.start(wid, body.command, body.thread, body.name, body.folder, body.shell)


@router.get("/api/ws/{wid}/terminals")
def terminals(wid: str):
    """The workspace's terminals, running or ended, without their output."""
    return terminal.listing(wid)


@router.get("/api/ws/{wid}/terminals/{term_id}")
def terminal_output(wid: str, term_id: str, lines: int | None = None):
    """A terminal and the end of its output: its last `lines` lines when given."""
    return {**terminal.get(wid, term_id), "output": terminal.output(wid, term_id, lines)}


@router.get("/api/ws/{wid}/terminals/{term_id}/stream")
async def terminal_stream(wid: str, term_id: str, at: int = -1):
    """The raw output after byte `at`. Waits up to 25 seconds for more, so the page can ask in a loop."""
    term = terminal.get(wid, term_id)
    for i in range(500):
        data, end = terminal.read(wid, term_id, at)
        if data or at < 0 or not term["running"]:
            break
        await asyncio.sleep(0.05)
        if i % 20 == 19:
            term = terminal.get(wid, term_id)
    return {"data": base64.b64encode(data).decode(), "at": end, "running": term["running"]}


@router.post("/api/ws/{wid}/terminals/{term_id}/input")
def terminal_input(wid: str, term_id: str, body: TerminalInput, request: Request):
    """What the owner types, and the size of the terminal on screen. What an agent types waits for the owner."""
    shown = request.headers.get("x-swim-agent")
    if getattr(request.state, "agent", None) and shown:
        return terminal.agent_types(wid, permissions.holder(shown)[1], term_id, body.data)
    terminal.send(wid, term_id, body.data, body.cols, body.rows)
    return {"ok": True}


@router.post("/api/ws/{wid}/terminals/{term_id}/stop")
def stop_terminal(wid: str, term_id: str):
    return terminal.stop(wid, term_id)


@router.delete("/api/ws/{wid}/terminals/{term_id}")
def remove_terminal(wid: str, term_id: str):
    terminal.remove(wid, term_id)
    return {"ok": True}


@router.post("/api/ws/{wid}/shortcuts")
def save_shortcut(wid: str, body: Shortcut):
    return terminal.save_shortcut(wid, body.command, body.name, body.folder)


@router.post("/api/ws/{wid}/shortcuts/remove")
def remove_shortcut(wid: str, body: Shortcut):
    return terminal.remove_shortcut(wid, body.command)


@router.post("/api/ws/{wid}/launch")
def launch(wid: str, body: Launch):
    """Start a saved shortcut, all its steps in order. Returns the terminal of the first one."""
    return terminal.launch(wid, body.command, body.thread)


@router.get("/api/ws/{wid}/urls")
def server_urls(wid: str):
    """The addresses the workspace's servers answer on, or did, each with the button that starts it (urls.py)."""
    return urls.available(wid)


@router.post("/api/ws/{wid}/open")
def open_in(wid: str, body: OpenIn, request: Request):
    """Open the thread's copy of the folder, or the workspace folder, in another app. Only for the page on the server's
    own screen: from another device it would open where nobody sees it."""
    if not getattr(request.state, "local", True):
        raise ValueError("Swim runs on another machine: Open in works only on that machine's own screen.")
    return apps.open_in(wid, body.app, body.thread)
