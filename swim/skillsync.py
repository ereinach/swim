"""Skills kept in step with the repo they came from. A skill added from a GitHub address (or bundled with Swim, which comes
from Anthropic's repo) remembers that address and a hash of its files as installed (`.source.json`). Once a day each is
fetched again: unchanged upstream, nothing; changed upstream and not edited here, updated in place; edited here as well,
left alone and flagged (`update`), for the owner to take with `sync(..., force=True)`. Standard library only."""
from __future__ import annotations

import os
import shutil
import sys
import threading
from pathlib import Path

from . import agents, store

EVERY = 24 * 3600


def _folders(wid: str) -> list[Path]:
    """Every skill folder in a workspace's library (Zero's included) and its agents' own skills."""
    root = store.state_dir(wid)
    return [p.parent for pat in ("skills/*/SKILL.md", "agents/*/skills/*/SKILL.md") for p in sorted(root.glob(pat))]


def upstream(url: str) -> dict[str, bytes] | None:
    """The files of a skill at its address now, as it would be installed; None when they cannot be read all (a GitHub
    that refuses, no network): a partial answer is never taken for a change."""
    page = agents._page(url)
    if not page:
        return None
    try:
        if page[2] == "tree":
            whole = agents._folder(page[0], page[1], page[3], page[4])
            return agents._adapt(agents._unzip(whole)) if whole else None
        name, data = agents.fetch(url)
        return agents._adapt(agents._unpack(name, data, "SKILL.md"))
    except (ValueError, OSError):
        return None


def sync(folder: Path, force: bool = False) -> str:
    """Bring one skill up to its source. Says what happened: `none` (no repo), `unreachable`, `current`, `updated`,
    `edited` (changed here and upstream: flagged) or `recorded` (a skill from before hashes: now it has one)."""
    src = store.read_json(folder / ".source.json") or {}
    if not agents._page(src.get("url", "")):
        return "none"
    files = upstream(src["url"])
    if files is None:
        return "unreachable"
    new, here = agents.digest(files), agents.digest(agents.folder_files(folder))
    if new == here:
        store.write_json(folder / ".source.json", {k: v for k, v in {**src, "hash": here, "checked": store.now()}.items() if k != "update"})
        return "current"
    if not force and src.get("hash") != here:  # edited here (or never hashed): the owner decides
        store.write_json(folder / ".source.json", {**src, "update": {"hash": new, "found": store.now()}, "checked": store.now()})
        return "edited" if src.get("hash") else "recorded"
    with store.lock:
        shutil.rmtree(folder)
        agents._write(folder, files)
    store.write_json(folder / ".source.json", {**{k: v for k, v in src.items() if k != "update"},
                                                "hash": new, "updated": store.now(), "checked": store.now()})
    return "updated"


def check(wid: str) -> dict[str, str]:
    """Each skill of a workspace with a repo behind it, brought up to date. Committed once when any changed."""
    out = {}
    for folder in _folders(wid):
        try:
            out[folder.name] = sync(folder)
        except Exception as exc:  # the next day's pass tries again
            print(f"Skill {folder.name} not synced: {exc}", file=sys.stderr)
    changed = [k for k, v in out.items() if v == "updated"]
    if changed:
        store.commit(wid, "Update skills from their repos: " + ", ".join(changed))
    return out


def routine(every: int = EVERY) -> threading.Event | None:
    """Once a day (and on starting, if the last pass is old), every workspace's skills checked. Off under pytest."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return None
    stop = threading.Event()
    last = store.state_dir("zero") / "runs" / "skillsync.json"

    def look() -> None:
        while True:
            if store.now()[:10] != (store.read_json(last) or {}).get("day"):
                for ws in store.workspaces():
                    check(ws["id"])
                for folder in sorted(agents.extras_dir().glob("*/SKILL.md")):  # `swim install`'s, outside any workspace
                    try:
                        sync(folder.parent, force=True)
                    except Exception as exc:
                        print(f"Skill {folder.parent.name} not synced: {exc}", file=sys.stderr)
                store.write_json(last, {"day": store.now()[:10]})
            if stop.wait(3600):
                return

    threading.Thread(target=look, daemon=True, name="skillsync").start()
    return stop
