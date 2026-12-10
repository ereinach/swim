"""Files a conversation names, opened in the projector for the owner to read and edit.

A path in a reply (`swim/web/core.js:115`, `.env`, `~/notes/plan.md`) becomes a link when it leads somewhere. A
relative one is looked for in the thread's copy of the folder, then in the workspace folder (where `.env` and what git
does not track live), then in its knowledge base. Only what is under the workspace folder or the owner's home is
reached. The projector shows a folder as an explorer beside an editor, and a file in the editor with its folder's
explorer folded away (`web/files.js`). The routes are the owner's only: an agent edits files itself.
Standard library only.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from . import store

TEXT_MAX = 2 * 1024 * 1024  # a larger file is not opened in the editor
LIST_MAX = 2000  # entries listed in one folder
SKIP = {".git", ".DS_Store"}
LINE_RE = re.compile(r"^(.*?)(?::(\d+))?(?::\d+)?$")  # path:line:column, as agents cite code


def _roots(wid: str, tid: str = "") -> list[Path]:
    """Where a relative path is looked for, in order."""
    folder = Path(store.workspace(wid)["path"])
    wt = store.state_dir(wid) / "worktrees" / tid if tid and re.fullmatch(r"[\w-]+", tid) else None
    return [p for p in (wt, folder, store.state_dir(wid) / "knowledge") if p and p.is_dir()]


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
    found = [p] if p.is_absolute() else [r / p for r in _roots(wid, tid)]
    for f in found:
        try:
            f = f.resolve()
        except (OSError, RuntimeError):
            continue
        if f.exists() and _allowed(wid, f):
            return f, line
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
    return p.stat().st_mtime_ns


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
    return {"path": str(p), "stamp": _stamp(p), "size": p.stat().st_size}
