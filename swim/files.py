"""Files a conversation names, opened in the projector for the owner to read and edit.

A path in a reply (`swim/web/core.js:115`, `.env`, `~/notes/plan.md`) becomes a link when it leads somewhere. A
relative one is looked for in the thread's copy of the folder, then in the workspace folder (where `.env` and what git
does not track live), then in its knowledge base. Only what is under the workspace folder or the owner's home is
reached. A bare name not found there (`.env` that lives in `server/`) is looked for a few folders down, and leads
to the one file of that name when there is only one. A file git ignores (`.env`, a local setting) is the folder's
before the thread's: the thread's is only a copy (deps.py), or one the merge would never carry, so the owner edits the
folder's. A save in a thread's copy is committed on its branch at once, which shows its Merge button, and the thread's
agent is told at its next turn which files the owner changed (`told`). The projector shows a folder as an explorer beside an editor, and a file in the editor with its folder's
explorer folded away (`web/files.js`). The routes are the owner's only: an agent edits files itself.
Standard library only.
"""
from __future__ import annotations

import os
import re
import tempfile
import time
from pathlib import Path

from . import pulse, store

TEXT_MAX = 2 * 1024 * 1024  # a larger file is not opened in the editor
LIST_MAX = 2000  # entries listed in one folder
SKIP = {".git", ".DS_Store"}
DEEP = 4  # how many folders down a bare name is looked for
DEEP_MAX = 4000  # entries looked at, at most, per root
DEEP_SKIP = SKIP | {".swim", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target", ".cache"}
LINE_RE = re.compile(r"^(.*?)(?::(\d+))?(?::\d+)?$")  # path:line:column, as agents cite code


def _roots(wid: str, tid: str = "") -> list[Path]:
    """Where a relative path is looked for, in order."""
    folder = Path(store.workspace(wid)["path"])
    wt = store.state_dir(wid) / "worktrees" / tid if tid and re.fullmatch(r"[\w-]+", tid) else None
    return [p for p in (wt, folder, store.state_dir(wid) / "knowledge") if p and p.is_dir()]


IGNORED_FOR = 5  # seconds a worktree's list of ignored files is kept
_IGNORED: dict[str, tuple[float, set[str]]] = {}


def _ignored(wt: Path, rel: str) -> bool:
    """Whether git ignores `rel` in the worktree `wt`: one git call per worktree every few seconds, not one per path."""
    at, names = _IGNORED.get(str(wt), (0.0, set()))
    if time.monotonic() - at > IGNORED_FOR:
        out = store._hgit(wt, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z")
        names = {n.rstrip("/") for n in out.stdout.split("\0") if n} if out.returncode == 0 else set()
        _IGNORED[str(wt)] = (time.monotonic(), names)
    parts = Path(rel).parts
    return any("/".join(parts[:i]) in names for i in range(1, len(parts) + 1))


def _thread_of(wid: str, p: Path) -> tuple[str, Path] | None:
    """The thread whose worktree holds `p`, and that worktree; None when it is elsewhere."""
    trees = (store.state_dir(wid) / "worktrees").resolve()
    if trees not in p.parents:
        return None
    tid = p.relative_to(trees).parts[0]
    return tid, trees / tid


def _folders(wid: str, p: Path) -> Path:
    """The folder's own file for a file git ignores in a thread's copy, when the folder has it; else `p`."""
    at = _thread_of(wid, p)
    if not at or not p.is_file():
        return p
    rel = p.relative_to(at[1])
    mine = Path(store.workspace(wid)["path"]).resolve() / rel
    return mine if mine.is_file() and _ignored(at[1], str(rel)) else p


def _below(root: Path, name: str) -> Path | None:
    """The one file or folder called `name` within DEEP folders of `root`; None when there is none, or several."""
    found, seen, level = [], 0, [root]
    for _ in range(DEEP):
        nxt = []
        for d in level:
            try:
                entries = list(os.scandir(d))
            except OSError:
                continue
            for e in entries:
                seen += 1
                if e.name == name:
                    found.append(Path(e.path))
                if e.name not in DEEP_SKIP and e.is_dir(follow_symlinks=False):
                    nxt.append(e.path)
            if len(found) > 1 or seen > DEEP_MAX:
                return None
        level = nxt
    return found[0] if found else None


def _allowed(wid: str, p: Path) -> bool:
    folder = Path(store.workspace(wid)["path"]).resolve()
    return any(p == r or r in p.parents for r in (folder, Path.home().resolve()))


def split(ref: str) -> tuple[str, int | None]:
    """`a/b.py:12:4` → ("a/b.py", 12)."""
    m = LINE_RE.match(ref.strip().strip("`"))
    return m.group(1), int(m.group(2)) if m.group(2) else None


def resolve(wid: str, tid: str, ref: str) -> tuple[Path, int | None]:
    """The file or folder a reference names, and the line it points at. KeyError when it leads nowhere reachable."""
    raw, line = split(ref)
    if not raw or "\x00" in raw or re.match(r"[a-z][\w+.-]*://", raw, re.I):
        raise KeyError(ref)
    p = Path(raw).expanduser()
    roots = _roots(wid, tid)
    if p.name.startswith(".env"):  # the folder's, not the thread's copy
        roots.sort(key=lambda r: r.resolve() != Path(store.workspace(wid)["path"]).resolve())
    found = [p] if p.is_absolute() else [r / p for r in roots]
    if not p.is_absolute() and "/" not in raw and not any(f.exists() for f in found):
        found = [f for f in (_below(r, raw) for r in roots[:2]) if f]
    for f in found:
        try:
            f = f.resolve()
        except (OSError, RuntimeError):
            continue
        if f.exists() and _allowed(wid, f):
            return _folders(wid, f), line
    raise KeyError(ref)


def shown(wid: str, tid: str, p: Path) -> str:
    """How a path is written for the owner: from the root it is under, or from the home folder."""
    for r in _roots(wid, tid):
        r = r.resolve()
        if p == r or r in p.parents:
            return str(p.relative_to(r)) or "."
    home = Path.home().resolve()
    return "~/" + str(p.relative_to(home)) if home in p.parents else str(p)


def which(wid: str, tid: str, refs: list[str]) -> dict:
    """For each reference, what it leads to: {"kind": "file" or "dir", "path": absolute, "line"}, or None."""
    out = {}
    for ref in refs[:300]:
        try:
            p, line = resolve(wid, tid, ref)
            out[ref] = {"kind": "dir" if p.is_dir() else "file", "path": str(p), "line": line, "shown": shown(wid, tid, p)}
        except KeyError:
            out[ref] = None
    return out


def _stamp(p: Path) -> int:
    """When the file last changed, in microseconds: a number a page can hold. Nanoseconds are past what JavaScript
    keeps exactly (2**53), so the stamp a page sent back was another one and every save was refused as stale."""
    return p.stat().st_mtime_ns // 1000


def listing(wid: str, path: str) -> dict:
    """A folder's entries, folders first."""
    p, _ = resolve(wid, "", path)
    if not p.is_dir():
        raise ValueError("This is not a folder.")
    entries = []
    for e in sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower())):
        if e.name in SKIP:
            continue
        entries.append({"name": e.name, "path": str(e), "dir": e.is_dir()})
        if len(entries) >= LIST_MAX:
            break
    return {"path": str(p), "name": p.name, "entries": entries, "more": len(entries) >= LIST_MAX}


def read(wid: str, path: str) -> dict:
    """A file's text for the editor, with the stamp a save must still find."""
    p, _ = resolve(wid, "", path)
    if not p.is_file():
        raise ValueError("This is not a file.")
    size = p.stat().st_size
    base = {"path": str(p), "name": p.name, "folder": str(p.parent), "size": size, "stamp": _stamp(p), "writable": os.access(p, os.W_OK)}
    if size > TEXT_MAX:
        return {**base, "text": None, "why": f"It is larger than {TEXT_MAX // (1024 * 1024)} MB."}
    data = p.read_bytes()
    if b"\x00" in data[:8192]:
        return {**base, "text": None, "why": "It is not a text file."}
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    return {**base, "text": text}


def write(wid: str, path: str, text: str, stamp: int | None = None) -> dict:
    """Save the owner's edit. Refused when the file changed on disk since it was read (`stamp`), so nothing is lost."""
    p, _ = resolve(wid, "", path)
    if not p.is_file():
        raise ValueError("This is not a file.")
    if stamp is not None and _stamp(p) != stamp:
        raise ValueError("The file changed on disk since it was opened. Reload it to see the change, then edit again.")
    mode = p.stat().st_mode
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".swim")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        os.chmod(tmp, mode & 0o7777)
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    _commit(wid, p)
    return {"path": str(p), "stamp": _stamp(p), "size": p.stat().st_size}


def _commit(wid: str, p: Path) -> None:
    """A file the owner saved in a thread's copy: committed on its branch, that file alone (the agent's work in progress
    stays its own), and noted on the thread for its agent's next turn. Never fails the save."""
    at = _thread_of(wid, p)
    if not at:
        try:  # a file of the knowledge base, or the principles: kept in their history as the owner's (kbhistory.py)
            rel = p.resolve().relative_to(store.state_dir(wid).resolve()).as_posix()
            if rel == "doctrine.md" or rel.startswith("knowledge/"):
                store.commit(wid, f"The owner edited {rel.removeprefix('knowledge/')}", (rel,))
        except Exception:
            pass
        return
    tid, wt = at
    rel = str(p.relative_to(wt))
    try:
        t = store.get_thread(wid, tid)
    except Exception:
        return
    if t.get("branch") and (wt / ".git").exists() and not _ignored(wt, rel):
        store._hgit(wt, "add", "--", rel)
        store._hgit(wt, *store._ident(wt), "commit", "-q", "--no-verify", "-m", f"The owner edited {rel}", "--", rel)
    with store.lock:
        t = store.get_thread(wid, tid)
        saved = t.get("owner_saved") or []
        if rel not in saved:
            t["owner_saved"] = [*saved, rel]
            store.save_thread(t)
    pulse.changed(wid, tid)  # the thread's Merge button shows now


def told(t: dict) -> str:
    """The files the owner saved in this thread's copy since its agent last heard, for its next turn; taken off the
    thread (call it under the store's lock, and save the thread)."""
    saved = t.pop("owner_saved", None)
    if not saved:
        return ""
    names = ", ".join(f"`{r}`" for r in saved)
    return (f"(From Swim: since your last reply the owner edited {names} themselves, in this thread's copy, and the change"
            " is committed on its branch. Read them again before you change them, and keep what the owner wrote.)")
