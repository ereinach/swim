"""The projector: what a thread shows beside its conversation.

A thread's agent projects something it made (an image, a page, a table, a document, a sound, a video) or an address
(a site it started) with a project block in its reply. Each item is a projection. A drawing in a reply
(`figure`) becomes one when the owner enlarges it. A projected file
is copied to `.swim/projections/<thread id>/<projection id>/`, so it stays as it was shown after
the thread's work moves on, is merged or is archived. The owner may keep one as a reference in the
knowledge base, or pin it: a pinned projection is an artefact, a central piece of its thread (`artefacts`), which
keeps the projector open there. How each kind of projection is drawn is the web app's business (`web/projector.js`).
"""
from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

from . import bookmarks, store

PROJECT_RE = re.compile(r"```project[ \t]*\n(.*?)```", re.S)
MARKS = ("artefact", "artifact")  # the last field of a project line that pins it
REFERENCES = "references"  # where a kept projection went before bookmarks: its files stay there


def parse_project(text: str) -> tuple[str, list[dict] | None]:
    """Split an agent reply into (text without project blocks, what those blocks project).

    One item per line: a file's path or an address, then ` | ` and a title when it needs one, then ` | artefact`
    when the agent pins it itself (`pin` on the item; `adopt`)."""
    blocks = PROJECT_RE.findall(text)
    if not blocks:
        return text.strip(), None
    items = []
    for line in "\n".join(blocks).splitlines():
        target, *rest = (x.strip() for x in re.sub(r"^\s*[-*]\s+", "", line).strip().split(" | "))
        pinned = bool(rest) and rest[-1].lower() in MARKS
        title, target = " | ".join(rest[:-1] if pinned else rest), target.strip("`")
        if target:
            items.append({"target": target, "title": " ".join(title.split())[:80], **({"pin": True} if pinned else {})})
    return PROJECT_RE.sub("", text).strip(), items


def _dir(wid: str, tid: str) -> Path:
    return store.state_dir(wid) / "projections" / tid


def project(wid: str, t: dict, items: list[dict]) -> tuple[list[dict], list[str]]:
    """Make the projections of one reply. Returns (them, why each of the others could not be made).

    They are numbered after the thread's own; the caller saves them on the thread (`projections`)."""
    made, failed = [], []
    n = len(t.get("projections") or [])
    for item in items:
        target, pid = item["target"], str(n + len(made) + 1)
        if re.match(r"https?://", target, re.I):
            made.append({"id": pid, "title": item["title"] or urlparse(target).netloc or target, "url": target, "time": store.now(), **mark(item)})
            continue
        try:
            src = Path(target).expanduser()
            src = src if src.is_absolute() else store.thread_dir(wid, t) / src
            if not src.is_file():
                raise ValueError("there is no such file")
            if src.stat().st_size > store.UPLOAD_MAX:
                raise ValueError(f"a file is at most {store.UPLOAD_MAX // (1024 * 1024)} MB")
            name = re.sub(r"[\\/\x00-\x1f]", "_", src.name).strip(" .") or "file"
            store.ignore(wid, "projections/")
            folder = _dir(wid, t["id"]) / pid
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, folder / name)
        except (OSError, ValueError, RuntimeError) as exc:
            failed.append(f"`{target}` could not be projected: {exc}.")
            continue
        # `source`: the file it was made from, which the Markdown editor edits while it is there (web/mdview.js)
        made.append({"id": pid, "title": item["title"] or name, "name": name, "size": (folder / name).stat().st_size, "time": store.now(), "source": str(src.resolve()), **mark(item)})
    return made, failed


def mark(item: dict) -> dict:
    return {"pin": True} if item.get("pin") else {}


def adopt(t: dict, shown: list[dict]) -> None:
    """The projections of a reply that its agent marked as artefacts are pinned on the thread, as the owner's click
    would. One the owner unpinned (`unpinned`, by title) stays so: only the owner pins it again."""
    refused = t.get("unpinned") or []
    for p in shown:
        if p.pop("pin", None) and p["title"] not in refused:
            t["artefacts"] = [*(x for x in t.get("artefacts") or [] if x != p["title"]), p["title"]]


FIGURE_MAX = 2 * 1024 * 1024


def figure(wid: str, tid: str, svg: str, title: str = "") -> dict:
    """A drawing from a reply (an `svg` or a `mindmap` block, drawn by the web app), kept as a projection to enlarge it.

    The same drawing is the same projection: enlarging it again opens the one made the first time."""
    svg, title = str(svg or "").strip(), " ".join(str(title or "").split())[:80] or "Figure"
    if not re.match(r"(<\?xml[^>]*>\s*)?<svg[\s>]", svg, re.I):
        raise ValueError("A figure is an SVG drawing.")
    data = svg.encode()
    if len(data) > FIGURE_MAX:
        raise ValueError("A figure is at most 2 MB.")
    key = hashlib.sha1(data).hexdigest()[:16]
    with store.lock:
        t = store.get_thread(wid, tid)
        found = next((p for p in t.get("projections") or [] if p.get("figure") == key), None)
        if found:
            return found
        pid = str(len(t.get("projections") or []) + 1)
        name = (re.sub(r"[^\w\- ]+", "", title).strip()[:60] or "figure") + ".svg"
        store.ignore(wid, "projections/")
        folder = _dir(wid, tid) / pid
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        p = {"id": pid, "title": title, "name": name, "size": len(data), "figure": key, "time": store.now()}
        t["projections"] = [*(t.get("projections") or []), p]
        store.save_thread(t)
    return p


def get(wid: str, tid: str, pid: str) -> dict:
    """One projection of a thread. KeyError if there is none."""
    found = next((p for p in store.get_thread(wid, tid).get("projections") or [] if p["id"] == pid), None)
    if not found:
        raise KeyError(pid)
    return found


def artefacts(t: dict) -> list[dict]:
    """A thread's artefacts: the projections the owner pinned, in the order they were pinned.

    A pin is kept by title (`artefacts` on the thread), as the projector's tabs are: projected again under the same
    title, the artefact is the newest one."""
    last = {p.get("title"): p for p in t.get("projections") or []}
    return [last[title] for title in t.get("artefacts") or [] if title in last]


def pin(wid: str, tid: str, pid: str, on: bool = True) -> list[str]:
    """The owner pins a projection as an artefact of its thread, or unpins it. Returns the thread's pinned titles."""
    with store.lock:
        t = store.get_thread(wid, tid)
        found = next((p for p in t.get("projections") or [] if p["id"] == pid), None)
        if not found:
            raise KeyError(pid)
        titles = [x for x in t.get("artefacts") or [] if x != found["title"]]
        if on:
            titles.append(found["title"])
        gone = [x for x in t.get("unpinned") or [] if x != found["title"]] + ([] if on else [found["title"]])
        if titles != (t.get("artefacts") or []) or gone != (t.get("unpinned") or []):
            t["artefacts"], t["unpinned"] = titles, gone  # unpinned: what an agent's mark does not pin again
            store.save_thread(t)
    return titles


def keep(wid: str, tid: str, url: str = "", file: str = "", folder: bool = False, title: str = "") -> dict:
    """Pin what is no projection yet: the site on screen in the browser (`url`), or a file or a folder opened from a
    link of the conversation (`file`: its path, never a copy, so it is read and edited where it is). It becomes a
    projection of the thread, pinned. Returns it."""
    url, file = str(url or "").strip(), str(file or "").strip()
    if bool(url) == bool(file) or (url and not re.match(r"https?://", url, re.I)):
        raise ValueError("An artefact is an address or a file.")
    name = file.rstrip("/").split("/")[-1] or file
    title = " ".join(str(title or "").split())[:80] or (name if file else urlparse(url).netloc or url)
    what = {"url": url} if url else {"file": file, **({"dir": True} if folder else {})}
    with store.lock:
        t = store.get_thread(wid, tid)
        ps = t.get("projections") or []
        p = next((x for x in reversed(ps) if all(x.get(k) == v for k, v in what.items())), None)
        if not p or artefacts({"projections": ps, "artefacts": [p["title"]]}) != [p]:   # none, or another took its title
            p = {"id": str(len(ps) + 1), "title": title, **what, "time": store.now()}
            t["projections"] = [*ps, p]
            store.save_thread(t)
    pin(wid, tid, p["id"])
    return p


def prompt(wid: str, t: dict | None) -> str:
    """What a thread's agent is told of its artefacts: one line each, with the file it was made from."""
    arts = artefacts(t or {})
    if not arts:
        return ""
    def line(p: dict) -> str:
        where = p.get("url") or p.get("file") or p.get("source") or str(_dir(wid, t["id"]) / p["id"] / p.get("name", ""))
        return f"- {p['title']}: `{where}`"
    return f"""
## Artefacts of this thread
The owner pinned these projections: they are this thread's artefacts, its central pieces, always shown beside the conversation. When the owner says "the artefact", "the document" or "the page" without more, they mean one of these (you may have pinned some yourself, with ` | artefact` in a project block). When you change one, project it again under the same title (a Markdown file shows live: do not project it again).
{chr(10).join(line(p) for p in arts)}
"""


FRAME_FIND = Path(__file__).parent / "web" / "framefind.js"
FRAME_PICK = (Path(__file__).parent / "pick.js", Path(__file__).parent / "web" / "framepick.js")


def with_find(page: bytes) -> bytes:
    """An HTML page as the projector shows it: with the small scripts that let Swim's find bar search inside it
    (web/framefind.js) and Annotate point at a part of it (pick.js, given a `module` of its own, then web/framepick.js),
    put before its last </body>, or at its end. The file itself is left as it is."""
    pick = b"(() => { const module = { exports: {} };\n" + b"\n".join(f.read_bytes() for f in FRAME_PICK) + b"\n})();"
    tag = b"<script>" + FRAME_FIND.read_bytes() + b"</script><script>" + pick + b"</script>"
    at = page.lower().rfind(b"</body>")
    return page + tag if at < 0 else page[:at] + tag + page[at:]


def path(wid: str, tid: str, pid: str) -> Path:
    """The file of a projection. KeyError if it has none."""
    p = get(wid, tid, pid)
    f = _dir(wid, tid) / pid / p.get("name", "")
    if not p.get("name") or not f.is_file():
        raise KeyError(pid)
    return f


def promote(wid: str, tid: str, pid: str) -> dict:
    """Bookmark a projection in the knowledge base, `bookmarks/` (bookmarks.py): a pointer to its address, or to the file
    it was made from (its `source` while it is there, else the projection's own copy). Returns the projection, with
    where it went (`saved`)."""
    p = get(wid, tid, pid)
    if p.get("saved") and (store.state_dir(wid) / "knowledge" / p["saved"]).is_file():
        return p
    if not store.part_on(wid, "knowledge"):
        raise ValueError("Knowledge is switched off in this workspace's Preferences")
    if p.get("url"):
        saved = bookmarks.save(wid, p["url"], p.get("title", ""))
    else:
        src = Path(p.get("source") or p.get("file") or "")
        where = src if p.get("source") or p.get("file") else path(wid, tid, pid)
        if not where.exists():
            where = path(wid, tid, pid)
        saved = bookmarks.save(wid, bookmarks.pointer(wid, where), p.get("title", ""))
    with store.lock:
        t = store.get_thread(wid, tid)
        p = next(x for x in t["projections"] if x["id"] == pid)
        p["saved"] = saved
        store.save_thread(t)
    return p
