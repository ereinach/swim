"""Bookmarks: the owner's pages kept in a workspace's knowledge base, `knowledge/bookmarks/`.

A bookmark is a pointer, not a copy: one small Markdown file per address, `bookmarks/<slug>.md`, holding its title, the
address, the day it was saved, who saved it and an optional note, never the page's text. The projector's Bookmark button
writes one (the site in the browser, a projected address); a projected file is kept in the same folder as it is
(projector.promote). The same address saved again updates its one file. The folder is made with the first bookmark.
Standard library only.
"""
from __future__ import annotations

import re
from datetime import date

from . import store

FOLDER = "bookmarks"
# the address on a line of its own, as a link `[https://…](https://…)` (what Swim's Markdown draws as one) or `<https://…>`
_ADDRESS = re.compile(r"^(?:<(\S+)>|\[[^\]\n]*\]\((\S+)\))$", re.M)
_SAVED = re.compile(r"^Saved (\d{4}-\d{2}-\d{2}) by (.+?)\.$", re.M)


def _same(url: str) -> str:
    """An address as compared: the same page with or without its last slash."""
    return url.strip().rstrip("/")


def slug(title: str, url: str) -> str:
    """The file's name, from its title, else its address: lowercase words joined by dashes."""
    words = re.sub(r"^\w+://(www\.)?", "", title.strip() or url.strip())
    s = re.sub(r"[^a-z0-9]+", "-", words.lower()).strip("-")[:60].strip("-")
    return s or "bookmark"


def text(title: str, url: str, by: str, note: str = "", day: str = "") -> str:
    """A bookmark's file."""
    out = f"# {title.strip() or url}\n\n[{url}]({url})\n\nSaved {day or date.today().isoformat()} by {by}.\n"
    return out + (f"\n{note.strip()}\n" if note.strip() else "")


def read(body: str) -> dict:
    """What a bookmark's file says: title, url, day, by and note. The url is "" when it holds none."""
    title = next((l[2:].strip() for l in body.splitlines() if l.startswith("# ")), "")
    url = _ADDRESS.search(body)
    saved = _SAVED.search(body)
    note = body[saved.end():].strip() if saved else ""
    return {"title": title, "url": (url.group(1) or url.group(2)) if url else "", "day": saved.group(1) if saved else "",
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
                out.append({**one, "name": k["name"]})
    return out


def find(wid: str, url: str) -> dict | None:
    return next((b for b in all(wid) if _same(b["url"]) == _same(url)), None)


def save(wid: str, url: str, title: str = "", note: str = "", by: str = "the owner") -> str:
    """Bookmark an address: a new file, or the one that already holds it brought up to date (its note kept when none is
    given). Returns the file's name in the knowledge base."""
    url = url.strip()
    if not re.match(r"^[a-z][a-z0-9+.-]*:\S+$", url, re.I) or url.lower().startswith(("javascript:", "data:")):
        raise ValueError("a bookmark needs an address, such as https://example.com")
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
        return store.write_knowledge(wid, name, text(title, url, by, note))


def prompt(wid: str) -> str:
    """The line an agent is told, in its knowledge base section."""
    return (f"- `{FOLDER}/` holds the owner's bookmarks: pointers to pages, one file each (a `# title` line, the address as a link "
            "`[https://…](https://…)` on its own line, `Saved YYYY-MM-DD by <who>.`, then an optional note; never the page's text). Add one when the "
            "owner asks you to, the same way; an address already there is updated in its file, not saved twice.")
