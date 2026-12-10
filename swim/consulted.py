"""What a reply drew on: every source that came into the agent's thinking during its turn, shown under the reply.

Each source is one item, `{"cat", "title", "read"}` and where it leads: `ref` (a pointer, sources.py), `url` (a web
page), `thread` (a thread of the workspace) or `path` (a file). `read` says whether the agent opened it, or only met
it: in a search's results, or named in its reply without reading it. A category is one line under the reply, in the
order of `CATS`: Swim's own first (`inner`), then what is outside it. Standard library only.
"""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import store

# key: (the line's label, inside Swim or outside)
CATS = {
    "knowledge": ("Knowledge", True), "history": ("History", True), "threads": ("Threads", True),
    "backlog": ("Backlog", True), "calendar": ("Calendar", True), "people": ("People", True), "mail": ("Mail", True),
    "calls": ("Calls", True), "attachments": ("Attachments", True), "skills": ("Skills", True),
    "web": ("Web", False), "resources": ("Apps and databases", False), "files": ("Files", False),
}
MAX = 300  # items a reply keeps
FOUND_MAX = 30  # items one search result may add
_URL = re.compile(r"https?://[^\s'\"<>()\[\]`]+")
_REF = re.compile(r"swim:(?:call|thread|mail|doc)/[^\s'\"<>()\[\]`]+")
_LOCAL = ("127.0.0.1", "localhost", "0.0.0.0", "::1")
_READERS = {"cat", "head", "tail", "sed", "nl", "less", "more", "jq", "awk", "wc", "bat", "python", "python3"}
_SEARCHERS = {"grep", "rg", "ag", "egrep", "fgrep"}
_THREAD_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")


def item(cat: str, title: str, read: bool = True, **where: str) -> dict:
    return {"cat": cat, "title": title[:160], "read": read, **{k: v for k, v in where.items() if v}}


def _key(x: dict) -> str:
    return x.get("ref") or x.get("url") or x.get("thread") or x.get("path") or f"{x['cat']}:{x['title']}"


def merge(seen: list[dict], items: list[dict]) -> bool:
    """Adds what is new to `seen`; one already there becomes read when it is read now. Whether `seen` changed."""
    at, changed = {_key(x): x for x in seen}, False
    for x in items:
        old = at.get(_key(x))
        if old is None and len(seen) < MAX:
            seen.append(x)
            at[_key(x)] = x
            changed = True
        elif old is not None and x["read"] and not old["read"]:
            old["read"], changed = True, True
    return changed


# ------------------------------------------------------------------ what a thing is

def of_ref(r: str, read: bool = True) -> dict | None:
    """A pointer, as a source."""
    m = re.fullmatch(r"swim:(call|thread|mail|doc)/([^#\s]+)(?:#[\d-]+)?", r.strip().rstrip(".,;:"))
    if not m:
        return None
    kind, path = m[1], m[2]
    part = path.split("/")
    if kind == "doc":
        doc = "/".join(part[1:])
        cat = "attachments" if doc.startswith("uploads/") else "knowledge"
        return item(cat, doc.removeprefix("uploads/"), read, ref=m[0])
    if kind == "thread":
        return item("threads", _thread_title(part[0], part[-1]), read, ref=m[0])
    if kind == "mail":
        return item("mail", unquote(part[-1]), read, ref=m[0])
    return item("calls", _thread_title("zero", part[-1]), read, ref=m[0])


def _thread_title(wid: str, tid: str) -> str:
    try:
        return store.get_thread(wid, tid).get("title") or tid
    except Exception:
        return tid


def of_path(wid: str, cwd: Path, p: str, read: bool = True) -> dict | None:
    """A file the agent read or met, by where it lies."""
    if not p:
        return None
    path = Path(p).expanduser()
    if not path.is_absolute():
        path = cwd / path
    try:
        path = path.resolve()
    except OSError:
        return None
    if not path.is_file():
        return None
    try:
        state = store.state_dir(wid).resolve()
    except Exception:
        state = None
    zero = (store.home() / "zero" / ".swim").resolve()
    for root, sub, cat in ((state, "knowledge", "knowledge"), (state, "history", "history"), (state, "threads", "threads"),
                           (state, "uploads", "attachments"), (zero, "people", "people"), (zero, "runs/calls", "calls"),
                           (state, "runs/mail", "mail"), (zero, "runs/mail", "mail"),
                           (state, "records/task", "backlog"), (state, "records/event", "calendar")):
        if root is None or not path.is_relative_to(root / sub):
            continue
        rel = path.relative_to(root / sub).as_posix()
        if cat == "knowledge":
            return item(cat, rel, read, ref=f"swim:doc/{wid}/{rel}")
        if cat in ("history", "threads"):
            tid = _THREAD_ID.search(path.name)
            if tid:
                return item(cat, _thread_title(wid, tid[0]), read, thread=tid[0])
            return item(cat, rel, read, path=str(path))
        if cat == "attachments":
            return item(cat, path.name, read, ref=f"swim:doc/{wid}/uploads/{rel}")
        return item(cat, rel, read, path=str(path))
    if path.name == "SKILL.md" or (state and path.is_relative_to(state)) or path.is_relative_to(zero):
        return None  # a skill is listed apart (agents.used); the rest of Swim's own files are no source
    try:
        title = path.relative_to(cwd.resolve()).as_posix()
    except ValueError:
        title = str(path).replace(str(Path.home()), "~", 1)
    return item("files", title, read, path=str(path))


def of_url(wid: str, url: str, read: bool = True) -> list[dict]:
    """An address: a page of the web, or one of Swim's own routes an agent reads."""
    url = url.rstrip(".,;:")
    u = urlparse(url)
    if (u.hostname or "") not in _LOCAL:
        return [item("web", (u.hostname or "").removeprefix("www.") + (u.path if u.path not in ("", "/") else ""), read, url=url)]
    q = parse_qs(u.query)
    if u.path.endswith("/source") and q.get("ref"):
        x = of_ref(q["ref"][0], read)
        return [x] if x else []
    for part, cat, title in (("/records/task", "backlog", "The backlog"), ("/records/event", "calendar", "The calendar"),
                             ("/people", "people", "People"), ("/mail", "mail", "The Inbox")):
        if part in u.path:
            return [item(cat, title, read)]
    return []


def of_tool(wid: str, cwd: Path, tool: str, inp: dict) -> list[dict]:
    """The sources one tool call opens or looks for."""
    if tool == "Read":
        x = of_path(wid, cwd, str(inp.get("file_path") or ""))
        return [x] if x else []
    if tool == "WebFetch":
        return of_url(wid, str(inp.get("url") or ""))
    if tool == "WebSearch":
        q = str(inp.get("query") or "").strip()
        return [item("web", f"Searched: {q}", True)] if q else []
    if tool == "ReadMcpResource":
        return [item("resources", f"{inp.get('server') or ''} · {inp.get('uri') or ''}".strip(" ·"))]
    if tool.startswith("mcp__"):
        _, server, name = (tool.split("__", 2) + [""])[:3]
        what = inp.get("tool_slug") or inp.get("slug") or ""
        tools = [t.get("tool_slug") for t in inp.get("tools") or [] if isinstance(t, dict) and t.get("tool_slug")]
        return [item("resources", f"{server} · {s}") for s in (tools or [what or name])]
    if tool == "Bash":
        return of_command(wid, cwd, str(inp.get("command") or ""))
    return []


def of_command(wid: str, cwd: Path, cmd: str) -> list[dict]:
    """A shell command: the addresses it calls, the pointers it reads, the files it reads or searches."""
    out: list[dict] = []
    for r in _REF.findall(cmd) if "/source" in cmd else []:
        x = of_ref(r)
        if x:
            out.append(x)
    for url in _URL.findall(cmd):
        if not url.rstrip(".,;:").endswith("/source"):
            out += of_url(wid, url)
    try:
        words = shlex.split(cmd.replace("\n", " ; "))
    except ValueError:
        words = cmd.split()
    verb, skip = "", False
    for w in words:
        if w in (";", "&&", "||", "|") or w.endswith(";"):
            verb = ""
            continue
        if not verb:
            verb = Path(w).name
            continue
        if skip or w in (">", ">>", "2>", "&>", "<<"):  # what a command writes to is no source
            skip = not skip
            continue
        if w.startswith("-") or "://" in w or verb not in _READERS | _SEARCHERS:
            continue
        x = of_path(wid, cwd, w, read=verb in _READERS)
        if x:
            out.append(x)
    return out


def found(wid: str, cwd: Path, tool: str, content) -> list[dict]:
    """What a tool's result shows without the agent opening it: a web search's pages, the files a search matched."""
    text = content if isinstance(content, str) else "\n".join(
        str(c.get("text") or "") for c in content or [] if isinstance(c, dict))
    out: list[dict] = []
    if tool == "WebSearch":
        for m in re.finditer(r"\{[^{}]*\"url\"\s*:\s*\"[^\"]+\"[^{}]*\}", text):
            try:
                link = json.loads(m[0])
            except ValueError:
                continue
            u = urlparse(link["url"])
            out.append(item("web", link.get("title") or u.hostname or link["url"], False, url=link["url"]))
        if not out:
            out = [y for url in _URL.findall(text) for y in of_url(wid, url, read=False)]
    elif tool == "Grep":
        for line in text.splitlines():
            x = of_path(wid, cwd, line.split(":", 1)[0].strip(), read=False)
            if x:
                out.append(x)
    return out[:FOUND_MAX]


def cited(wid: str, text: str) -> list[dict]:
    """What a reply names without having read it: its pointers and web addresses."""
    out = [x for r in _REF.findall(text) if (x := of_ref(r, read=False))]
    return out + [y for url in _URL.findall(text) for y in of_url(wid, url, read=False) if y["cat"] == "web"]
