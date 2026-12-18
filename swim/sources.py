"""Sources: where what Swim knows comes from, and the pointers to them.

Swim keeps no copy of what a source says, only that it says something about a subject, and where. A
source is dated and does not change afterwards (a call, a message, a mail, a document the owner wrote),
so a pointer to it never goes wrong: at worst a subject has more sources than it points to. What a page
or a person says is found by reading the passages it points to, the newest first when they disagree.

A pointer is a markdown link whose address names the source, and the passage in it after `#`:

    swim:call/<thread id of Zero>#12-18          turns 12 to 18 of a recorded call (1 is the first turn)
    swim:thread/<workspace>/<thread id>#4-6      messages 4 to 6 of a thread (by their number)
    swim:mail/<workspace>/<conversation key>#2   the 2nd message of a mail conversation (the key %-encoded)
    swim:doc/<workspace>/<path>                  a file of the knowledge base, or `uploads/<id>`, a file
                                                   the owner dropped in a chat
    https://…                                      a page on the web, which the agent reads itself

The index is the pointers, grouped by subject: in People, each interaction points to where it happened
(`cite`); in a workspace, `knowledge/index/<subject>.md` lists what touches that subject, one line each,
with the subjects it holds and never what it says. A summary built from them (what we know about someone,
portrait.py) is a cache: it orients, and the source is what is cited or decided on.

A workspace reads its own sources. A call belongs to Zero, and is read by the workspaces it was sent to
(the threads it started, `started`). Zero reads everyone's. Standard library only.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote, unquote

from . import store

MAX = 20000  # characters of a passage given at once
LINK = re.compile(r"\]\(((?:swim|swarmy):[^)\s]+)\)")  # legacy-name: pointers written before the rename


class Unknown(KeyError):
    """The reference names no source this workspace can read. The message says why."""

    def __str__(self) -> str:
        return self.args[0] if self.args else "no such source"


def ref(kind: str, *path: str, part: str = "") -> str:
    """A reference: `ref("call", tid, part="12-18")`. A mail key is encoded here."""
    return f"swim:{kind}/" + "/".join(quote(p, safe="/-_.") if kind == "mail" else p for p in path) + (f"#{part}" if part else "")


def parse(r: str) -> tuple[str, list[str], tuple[int, int] | None]:
    """(kind, path, (first, last) or None for the whole source)."""
    m = re.fullmatch(r"(?:swim|swarmy):(call|thread|mail|doc)/([^#\s]+)(?:#(\d+)(?:-(\d+))?)?", r.strip())  # legacy-name
    if not m:
        raise Unknown(f"not a source reference: {r!r}")
    kind, path = m[1], m[2]
    parts = path.split("/", 1) if kind == "doc" else path.split("/")
    if kind == "mail":
        parts = [parts[0], unquote("/".join(parts[1:]))]
    span = (int(m[3]), int(m[4] or m[3])) if m[3] else None
    if span and span[1] < span[0]:
        span = (span[1], span[0])
    return kind, parts, span


def _cut(items: list[str], span: tuple[int, int] | None) -> str:
    """The numbered items of the span (1-based), or all of them."""
    lo, hi = span or (1, len(items))
    picked = [f"{n}. {items[n - 1]}" for n in range(max(1, lo), min(hi, len(items)) + 1)]
    if not picked:
        raise Unknown(f"the source has {len(items)} parts, none in {lo}-{hi}")
    text = "\n\n".join(picked)
    return text if len(text) <= MAX else text[:MAX] + f"\n\n[cut at {MAX} characters: ask for a smaller part]"


def _own(wid: str, other: str) -> None:
    store.workspace(other)  # KeyError when there is no such workspace
    if wid != "zero" and other != wid:
        raise Unknown(f"a source of {other} is not this workspace's")


def _call(wid: str, path: list[str], span) -> dict:
    tid = path[0]
    try:
        t = store.get_thread("zero", tid)
    except KeyError:
        raise Unknown(f"there is no call {tid}") from None
    call = (t["messages"][0].get("call") if t["messages"] else None) or {}
    if not call:
        raise Unknown(f"thread {tid} is not a call")
    if wid != "zero" and not any(s.get("workspace") == wid for s in t.get("started") or []):
        raise Unknown("this call was not sent to this workspace")
    turns = [f"{x.get('who') or 'Someone'}: {x['text']}" for x in call.get("chat") or []]
    if not turns:  # a recorder that gave notes only
        turns = [call.get("notes") or ""]
    return {"title": f"Call: {call.get('title') or 'untitled'}", "date": call.get("date") or t["created"][:10],
            "text": _cut(turns, span), "parts": len(turns), "open": {"workspace": "zero", "thread": tid}}


QUEUED = "[queued, not sent yet: it comes to the agent when its turn ends]"


def _thread(wid: str, path: list[str], span) -> dict:
    if len(path) != 2:
        raise Unknown("a thread is named swim:thread/<workspace>/<thread id>")
    other, tid = path
    _own(wid, other)
    try:
        t = store.get_thread(other, tid)
    except KeyError:
        raise Unknown(f"there is no thread {tid} in {other}") from None
    ms = t["messages"]
    # A message the owner queued is not said yet: its agent takes it in when the turn ends, and reading it here
    # would have the agent answer it early. Its place is kept, so the numbers stay those of the thread.
    items = [f"{m['who']} ({m['time'][:16].replace('T', ' ')}): " + (QUEUED if m.get("pending") else m["text"]) for m in ms]
    return {"title": t["title"], "date": t["created"][:10], "text": _cut(items, span), "parts": len(items),
            "open": {"workspace": other, "thread": tid}}


def _mail(wid: str, path: list[str], span) -> dict:
    from . import mail
    other, ck = path
    _own(wid, other)
    try:
        c = mail.conversation(other, mail.find(other, ck) or ck, read=False)  # a mailbox's own id (a Gmail address's end) too
    except KeyError:
        raise Unknown("there is no such mail conversation") from None
    items = [f"{m['from'].get('name') or m['from'].get('address')} ({m['date'][:16].replace('T', ' ')}): {m.get('body') or m.get('snippet') or ''}"
             for m in c["messages"]]
    return {"title": f"Mail: {c['subject']}", "date": c["messages"][0]["date"][:10], "text": _cut(items, span),
            "parts": len(items), "open": {"workspace": other, "mail": c["key"]}}


def _doc(wid: str, path: list[str], span) -> dict:
    if len(path) != 2:
        raise Unknown("a document is named swim:doc/<workspace>/<path>")
    other, name = path
    _own(wid, other)
    if name.startswith("uploads/"):
        try:
            u = store.get_upload(other, name.split("/")[1])  # uploads/<id>[/<file name>]
            p: Path = store.upload_path(other, u["id"])
            title = u.get("name") or p.name
        except (KeyError, FileNotFoundError, ValueError):
            raise Unknown(f"there is no upload {name}") from None
    else:
        try:
            p, title = store.knowledge_path(other, name), name
        except (KeyError, ValueError, FileNotFoundError):
            raise Unknown(f"there is no document {name}") from None
    try:
        text = p.read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError):
        raise Unknown(f"there is no document {name}") from None
    except UnicodeDecodeError:
        return {"title": title, "date": "", "text": f"(a binary file: read it at {p})", "parts": 1, "open": {"workspace": other, "doc": name}}
    paragraphs = [x.strip() for x in re.split(r"\n\s*\n", text) if x.strip()] or [""]
    return {"title": title, "date": "", "text": _cut(paragraphs, span) if span else text[:MAX], "parts": len(paragraphs),
            "open": {"workspace": other, "doc": name}}


KINDS = {"call": _call, "thread": _thread, "mail": _mail, "doc": _doc}


def read(wid: str, r: str) -> dict:
    """The passage a reference points to, as the workspace `wid` may read it:
    {"ref", "kind", "title", "date", "text", "parts", "open"}. `text` numbers its parts, as the reference does."""
    kind, path, span = parse(r)
    try:
        got = KINDS[kind](wid, path, span)
    except KeyError as exc:
        raise exc if isinstance(exc, Unknown) else Unknown(str(exc)) from None
    return {"ref": r.strip(), "kind": kind, **got}


def renamed(text: str, old: str, new: str) -> str:
    """The text with its pointers into workspace `old` pointing into `new` (rename.py): a source's, or any address
    that names a workspace (a record's, links.py)."""
    return re.sub(rf"\bswim:(?!call/|person/|interaction/)([a-z]+)/{re.escape(old)}/", lambda m: f"swim:{m[1]}/{new}/", text)


def cited(text: str) -> list[str]:
    """The references a markdown text points to, in order, each once."""
    return list(dict.fromkeys(LINK.findall(text or "")))


def broken(wid: str) -> list[tuple[str, str, str]]:
    """The pointers of the knowledge base that lead nowhere: (page, reference, why)."""
    out = []
    for k in store.list_knowledge(wid):
        if not k["name"].endswith(".md"):
            continue
        try:
            text = store.read_knowledge(wid, k["name"])
        except FileNotFoundError:
            continue
        for r in cited(text):
            try:
                read(wid, r)
            except Unknown as exc:
                out.append((k["name"], r, str(exc)))
    return out
