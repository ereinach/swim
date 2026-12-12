"""Bookmarks: the owner's pages kept in a workspace's knowledge base, `knowledge/bookmarks/`.

A bookmark is a pointer, not a copy: one small Markdown file per address, `bookmarks/<slug>.md`, holding its title, the
address, the day it was saved, who saved it and an optional note, never the page's text. The address is a web address, or
a file's: `swim:doc/<ws>/<path>` for one of the knowledge base or the uploads, else its path (`pointer`). The bookmark icon
on each projector tab writes one (the browser's page where the owner is now, a projected address or file, a file opened
from a link), and a line in `index/bookmarks.md` that points to it (`indexed`). The same address saved again updates its
one file and its one line. The folder is made with the first bookmark. Standard library only.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import store

FOLDER = "bookmarks"
# the address on a line of its own, as a link `[https://…](https://…)` (what Swim's Markdown draws as one) or `<https://…>`
_ADDRESS = re.compile(r"^(?:<(\S+)>|\[[^\]\n]*\]\((?:<([^>\n]+)>|(\S+))\))$", re.M)  # `(<a path with spaces>)` too
_SAVED = re.compile(r"^Saved (\d{4}-\d{2}-\d{2}) by (.+?)\.$", re.M)


def _same(url: str) -> str:
    """An address as compared: the same page with or without its last slash."""
    return url.strip().rstrip("/")


def slug(title: str, url: str) -> str:
    """The file's name, from its title, else its address: lowercase words joined by dashes."""
    words = re.sub(r"^\w+://(www\.)?", "", title.strip() or url.strip())
    s = re.sub(r"[^a-z0-9]+", "-", words.lower()).strip("-")[:60].strip("-")
    return s or "bookmark"


def link(url: str) -> str:
    """An address as Markdown's link target: in `<…>` when it holds a space (a file's path)."""
    return f"<{url}>" if re.search(r"\s", url) else url


def pointer(wid: str, path: Path | str) -> str:
    """The address of a file: `swim:doc/<ws>/<path>` when it is in the knowledge base or the uploads, else its path. A
    thread's copy of the folder (its worktree) is named by the same path in the folder, where it lands once merged."""
    p, sd = Path(path).resolve(), store.state_dir(wid).resolve()
    for root, pre in ((sd / "knowledge", ""), (sd / "uploads", "uploads/")):
        if root in p.parents:
            rel = p.relative_to(root).as_posix()
            return f"swim:doc/{wid}/{pre}{rel.split('/')[0] if pre else rel}"   # an upload is named by its id
    wt = sd / "worktrees"
    if wt in p.parents:
        rest = p.relative_to(wt).parts[1:]
        if rest:
            return str(Path(store.workspace(wid)["path"]).resolve().joinpath(*rest))
    return str(p)


def local(wid: str, url: str) -> str:
    """The file a bookmark's address names, as an absolute path, or "" for a web address."""
    m = re.match(r"swim:doc/([^/]+)/(.+)$", url)
    if m:
        sd = store.state_dir(m.group(1))
        if m.group(2).startswith("uploads/"):
            try:
                return str(store.upload_path(m.group(1), m.group(2).split("/")[1]))
            except KeyError:
                return ""
        return str((sd / "knowledge" / m.group(2)).resolve())
    return url if url.startswith("/") else ""


def text(title: str, url: str, by: str, note: str = "", day: str = "") -> str:
    """A bookmark's file."""
    out = f"# {title.strip() or url}\n\n[{url}]({link(url)})\n\nSaved {day or date.today().isoformat()} by {by}.\n"
    return out + (f"\n{note.strip()}\n" if note.strip() else "")


def read(body: str) -> dict:
    """What a bookmark's file says: title, url, day, by and note. The url is "" when it holds none."""
    title = next((l[2:].strip() for l in body.splitlines() if l.startswith("# ")), "")
    url = _ADDRESS.search(body)
    saved = _SAVED.search(body)
    note = body[saved.end():].strip() if saved else ""
    return {"title": title, "url": next((g for g in url.groups() if g), "") if url else "", "day": saved.group(1) if saved else "",
            "by": saved.group(2) if saved else "", "note": note}


def all(wid: str) -> list[dict]:
    """Every bookmark of a workspace, with its file's `name` in the knowledge base."""
    out = []
    for k in store.list_knowledge(wid):
        if k["name"].startswith(FOLDER + "/") and k["name"].endswith(".md"):
            try:
                one = read(store.read_knowledge(wid, k["name"]))
            except OSError:
                continue
            if one["url"]:
                out.append({**one, "name": k["name"], "path": local(wid, one["url"])})
    return out


def find(wid: str, url: str) -> dict | None:
    return next((b for b in all(wid) if _same(b["url"]) == _same(url)), None)


def save(wid: str, url: str, title: str = "", note: str = "", by: str = "the owner") -> str:
    """Bookmark an address: a new file, or the one that already holds it brought up to date (its note kept when none is
    given). Returns the file's name in the knowledge base."""
    url = url.strip()
    if not (re.match(r"^[a-z][a-z0-9+.-]*:\S+$", url, re.I) or re.match(r"^/[^\n<>]+$", url)) \
            or url.lower().startswith(("javascript:", "data:")):
        raise ValueError("a bookmark needs an address, such as https://example.com, or a file's path")
    if not store.part_on(wid, "knowledge"):
        raise ValueError("Knowledge is switched off in this workspace's Preferences")
    title = " ".join(title.split())[:120]
    with store.lock:
        old = find(wid, url)
        if old:
            name = old["name"]
            title, note = title or old["title"], note or old["note"]
        else:
            kb, stem, n = store.state_dir(wid) / "knowledge", slug(title, url), 1
            while (kb / FOLDER / f"{stem}{'' if n == 1 else f'-{n}'}.md").exists():
                n += 1
            name = f"{FOLDER}/{stem}{'' if n == 1 else f'-{n}'}.md"
        name = store.write_knowledge(wid, name, text(title, url, by, note))
        indexed(wid, name, title or url, url, by)
        return name


INDEX = "index/bookmarks.md"


def indexed(wid: str, name: str, title: str, url: str, by: str = "the owner") -> None:
    """The bookmark's line in `index/bookmarks.md`, newest first: the day, `bookmark`, who saved it, its title, then the
    pointer to its file and the address. Saved again, its line moves up, never twice."""
    try:
        old = store.read_knowledge(wid, INDEX)
    except (OSError, KeyError, ValueError):
        old = ""
    head, lines = [], []
    for l in old.splitlines():
        (lines if l.startswith("- ") else head if not lines else []).append(l)
    if not head:
        head = ["# Bookmarks", "", "The owner's bookmarks: pages and files kept as pointers, one file each under `bookmarks/`.", ""]
    me = f"swim:doc/{wid}/{name}"
    title = " ".join(title.replace("[", "(").replace("]", ")").split())
    at = f"[{url}]({link(url)})" if not url.startswith("swim:") else f"[{url.split('/')[-1]}]({url})"
    line = f"- {date.today().isoformat()} · bookmark · {by} · {title} → [{name}]({me}) · {at}"
    lines = [line] + [l for l in lines if f"]({me})" not in l]
    store.write_knowledge(wid, INDEX, "\n".join(head).rstrip() + "\n\n" + "\n".join(lines) + "\n")


def prompt(wid: str) -> str:
    """The line an agent is told, in its knowledge base section."""
    return (f"- `{FOLDER}/` holds the owner's bookmarks: pointers to pages, one file each (a `# title` line, the address as a link "
            "`[https://…](https://…)` on its own line, `Saved YYYY-MM-DD by <who>.`, then an optional note; never the page's text). Add one when the "
            "owner asks you to, the same way; an address already there is updated in its file, not saved twice.")
