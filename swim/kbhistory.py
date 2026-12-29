"""The history of the knowledge base and the principles: who changed what, and a way back.

A workspace's `.swim/` is a git repository of its own, so every change there was always kept. What was missing is
whose it was and a way to see and undo it: an agent edits the files in place, and its change was swept into
whatever commit came next, named after something else. So the knowledge base and the principles
(`store.VERSIONED`) are committed apart: a write through Swim commits its file alone (`store._versioned`, with the
thread an agent called from), and what a turn edited in place is committed when it ends, with its thread
(`stamp`, from `agent._finish`; a `Thread:` trailer). `history` lists the changes of one file, of the principles or
of the whole knowledge base; `change` gives one as a diff; `undo` takes one back, that path only, as
`agents.undo` does for a specialist's lesson. Two turns that end close together in one workspace: the first to
end takes what both had edited so far. Standard library only.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from . import store

MOST = 50  # changes listed
CLIP = 20000  # a diff's characters shown
SEP, END = "\x1f", "\x1e"


def _g(sd: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "user.name=Swim", "-c", "user.email=swim@localhost", "-c", "commit.gpgsign=false",
                           "-c", "core.quotepath=false", *args], cwd=sd, input=stdin, capture_output=True, text=True, check=False)


def path(of: str) -> str:
    """Where `of` is in `.swim/`: "principles", "knowledge" (all of it) or "knowledge/<a file or a folder>"."""
    of = (of or "").strip().strip("/")
    if of == "principles":
        return "doctrine.md"
    if of == "knowledge":
        return of
    if of.startswith("knowledge/"):
        return "knowledge/" + store._kb_name(of[len("knowledge/"):])
    raise ValueError("a history is of the principles, the knowledge base or one of its files")


def stamp(wid: str, tid: str = "") -> list[str]:
    """Commit what changed in the knowledge base and the principles since their last commit, as thread `tid`'s
    (a turn of its agent just ended). The files changed; nothing changed, nothing committed. Never fails the caller."""
    try:
        sd = store.state_dir(wid)
        with store.lock:
            for p in store.VERSIONED:  # one at a time: a path git knows nothing of (no knowledge yet) fails the whole command
                _g(sd, "add", "-A", "--", p)
            names = [n for n in _g(sd, "diff", "--cached", "--name-only", "-z", "--", *store.VERSIONED).stdout.split("\0") if n]
            if not names:
                return []
            short = [n[len("knowledge/"):] if n.startswith("knowledge/") else "principles" for n in names]
            what = "Knowledge: " + ", ".join(short[:3]) + (f" and {len(short) - 3} more" if len(short) > 3 else "")
            if short == ["principles"]:
                what = "Principles updated"
            _g(sd, "commit", "-q", "-m", what + (f"\n\nThread: {tid}" if tid else ""), "--", *names)
        return names
    except Exception:
        return []


def _title(wid: str, tid: str) -> str:
    try:
        return next((t.get("title") or "" for t in store.thread_heads(wid, shared=True) if t["id"] == tid), "")
    except Exception:
        return ""


def history(wid: str, of: str, most: int = MOST) -> list[dict]:
    """The changes to `of`, newest first: `sha`, `at`, `what` (the commit's first line), the `files` it touched
    there, and the `thread` it was made from with its `title` (none: the owner's own, or made before threads were kept)."""
    p, sd = path(of), store.state_dir(wid)
    got = _g(sd, "log", f"-n{most}", f"--format={END}%H{SEP}%aI{SEP}%s{SEP}%(trailers:key=Thread,valueonly,separator=%x20)",
             "--name-only", "--", p).stdout
    out = []
    for entry in got.split(END)[1:]:
        head, _, rest = entry.partition("\n")
        sha, at, what, thread = (head.split(SEP) + ["", "", "", ""])[:4]
        thread = thread.strip() if re.fullmatch(r"[0-9a-z-]+", thread.strip()) else ""
        files = [("principles" if f == "doctrine.md" else f[len("knowledge/"):]) for f in rest.splitlines() if f.strip()]
        out.append({"sha": sha, "at": at, "what": what, "files": files, "thread": thread,
                    "title": _title(wid, thread) if thread else ""})
    return out


def change(wid: str, of: str, sha: str) -> dict:
    """One change as a diff of `of`, cut at `CLIP`."""
    if not re.fullmatch(r"[0-9a-f]{7,40}", sha or ""):
        raise KeyError(sha)
    got = _g(store.state_dir(wid), "show", "--format=", "--no-color", sha, "--", path(of))
    if got.returncode:
        raise KeyError(sha)
    return {"sha": sha, "diff": got.stdout[:CLIP], "cut": len(got.stdout) > CLIP}


def undo(wid: str, of: str, sha: str) -> dict:
    """Take one change back: what it did to `of` is reversed, and nothing else. A file it removed comes back."""
    if not re.fullmatch(r"[0-9a-f]{7,40}", sha or ""):
        raise KeyError(sha)
    p, sd = path(of), store.state_dir(wid)
    with store.lock:
        patch = _g(sd, "diff", "--binary", sha, f"{sha}~1", "--", p)
        if patch.returncode or not patch.stdout:
            raise ValueError("this change cannot be undone")
        if _g(sd, "apply", "--whitespace=nowarn", stdin=patch.stdout).returncode:
            raise ValueError("later changes build on this one: undo those first, or edit the file")
        was = _g(sd, "log", "-n1", "--format=%s", sha).stdout.strip()
        _g(sd, "add", "-A", "--", p)
        _g(sd, "commit", "-q", "-m", f"Undo: {was}"[:120], "--", p)
    try:
        from . import pulse
        pulse.changed(wid)
    except Exception:
        pass
    return {"undone": sha, "what": was}
