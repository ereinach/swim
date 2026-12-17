"""The explorer's first source: the folders of the machine Swim runs on (this computer, or the server in remote mode).

A folder listed (its entries with their size and date), a file peeked at (its first lines, or that it is an image),
and an image given whole for its thumbnail. web/explorer.js draws them; another source (a Drive) answers the same
three questions. The owner's only (routes/explorer.py). Standard library only.
"""
from __future__ import annotations

from pathlib import Path

LIST_MAX = 3000          # entries of one folder listed at most
PEEK_LINES = 60          # lines of a text file the preview shows
PEEK_BYTES = 16_000      # bytes read for them
RAW_MAX = 25_000_000     # an image larger than this gets no thumbnail
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
          ".svg": "image/svg+xml", ".avif": "image/avif", ".bmp": "image/bmp", ".ico": "image/x-icon"}
PLACES = ("Desktop", "Documents", "Downloads", "code", "Code", "Projects")


def where(path: str) -> Path:
    """The folder or file a path names; empty is home."""
    return Path(path.strip() or "~").expanduser().resolve()


def places() -> list[dict]:
    """Home and the usual folders under it. "code" and "Code" are one folder on a disk that ignores case (the Mac's): once."""
    home, seen, out = Path.home(), set(), [{"name": "Home", "path": str(Path.home())}]
    for n in PLACES:
        try:
            st = (home / n).stat()
        except OSError:
            continue
        if (home / n).is_dir() and (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            out.append({"name": n, "path": str(home / n)})
    return out


def listing(path: str = "", hidden: bool = False) -> dict:
    """A folder's entries, folders first: name, dir, size (files), mtime. A folder it may not read lists nothing, `denied`."""
    here = where(path)
    if not here.is_dir():
        raise ValueError("not a folder")
    entries, denied = [], False
    try:
        for p in here.iterdir():
            if not hidden and p.name.startswith("."):
                continue
            try:
                st, is_dir = p.stat(), p.is_dir()
            except OSError:
                continue
            entries.append({"name": p.name, "dir": is_dir, "size": None if is_dir else st.st_size, "mtime": int(st.st_mtime)})
            if len(entries) >= LIST_MAX:
                break
    except PermissionError:
        denied = True
    entries.sort(key=lambda e: (not e["dir"], e["name"].lower()))
    return {"path": str(here), "name": here.name or str(here), "parent": str(here.parent) if here.parent != here else None,
            "folders": [e["name"] for e in entries if e["dir"]], "entries": entries, "more": len(entries) >= LIST_MAX,
            "denied": denied, "places": places()}


def _text(p: Path) -> str | None:
    """The first lines of a file that reads as text, else None."""
    try:
        with p.open("rb") as f:
            head = f.read(PEEK_BYTES)
    except OSError:
        return None
    if b"\0" in head:
        return None
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError as e:
        if e.start < len(head) - 4:  # not a character cut at the end of what was read
            return None
        text = head[:e.start].decode("utf-8")
    return "\n".join(text.splitlines()[:PEEK_LINES])


def peek(path: str) -> dict:
    """What the preview shows of a file or a folder."""
    p = where(path)
    if not p.exists():
        raise KeyError(path)
    st = p.stat()
    out = {"path": str(p), "name": p.name or str(p), "dir": p.is_dir(), "mtime": int(st.st_mtime)}
    if p.is_dir():
        try:
            out["count"] = sum(1 for c in p.iterdir() if not c.name.startswith("."))
        except PermissionError:
            out["denied"] = True
        return out
    out["size"] = st.st_size
    if p.suffix.lower() in IMAGES:
        out["kind"] = "image"
    else:
        text = _text(p)
        out["kind"] = "text" if text is not None else "other"
        if text is not None:
            out["text"] = text
    return out


def image(path: str) -> tuple[Path, str]:
    """An image file and its type, for a thumbnail. Anything else is refused."""
    p = where(path)
    kind = IMAGES.get(p.suffix.lower())
    if not kind or not p.is_file():
        raise ValueError("not an image")
    if p.stat().st_size > RAW_MAX:
        raise ValueError("too large for a thumbnail")
    return p, kind


def make_folder(path: str, name: str) -> str:
    """Make a folder named `name` inside `path`; answers its path."""
    here, name = where(path), name.strip()
    if not here.is_dir():
        raise ValueError("not a folder")
    if not name or name in (".", "..") or "/" in name or "\\" in name:
        raise ValueError("give a name without slashes")
    made = here / name
    made.mkdir(exist_ok=True)
    return str(made)
