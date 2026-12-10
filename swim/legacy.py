"""Swim was called Swarmy. What still answers to the old name, and the one move from the old places to the new.

scripts/rename-to-swim.py leaves this file as it is: it names the old name on purpose.

What still answers to the old name:
- the environment: each `SWARMY_<x>` is read as `SWIM_<x>` when that is not set (`alias_env`, on import of swim);
- the headers `X-Swarmy` and `X-Swarmy-Agent`, read as `X-Swim` and `X-Swim-Agent` (`Headers`): a page, a window or an agent
  started before the rename still gets in;
- the command `swarmy` and `python -m swarmy` (the `swarmy/` shims), and its gate.py, which agents working at the time of
  the move still call;
- pointers written `swarmy:thread/…` (sources.py reads both).

The move (`migrate`, run once when Swim starts, from store.init), each step only when what it moves is still there:
1. `~/.swarmy` becomes `~/.swim`, unless SWIM_HOME (or SWARMY_HOME) names another place;
2. in each workspace folder, `.swarmy/` becomes `.swim/`, and the folder's git ignores both; in it, the paths written
   `…/.swarmy/…`, the pointers `swarmy:` and the threads' branches `swarmy/<id>` are written again;
3. the branches `swarmy/<id>` become `swim/<id>`, and the threads' worktrees are repaired;
4. Claude Code's conversations, kept under each folder's path (`~/.claude/projects/<path, dashed>/`), are renamed too.
Each old place is left as a link to the new one, so an agent or a terminal working at the time finds its files. The
links go once no agent is working (`tidy`, when Swim starts). The desktop app moves its own folder (desktop/legacy.js).
Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

OLD, NEW = "swarmy", "swim"
OLD_ENV, NEW_ENV = "SWARMY_", "SWIM_"
_done = [False]


def alias_env(env=os.environ) -> None:
    """Each SWARMY_<x> as SWIM_<x>, when that is not set."""
    for k, v in list(env.items()):
        if k.startswith(OLD_ENV):
            env.setdefault(NEW_ENV + k[len(OLD_ENV):], v)


def old_env(env: dict) -> dict:
    """The same variables under the old names too: what an agent was taught before the rename still works."""
    return {**env, **{OLD_ENV + k[len(NEW_ENV):]: v for k, v in env.items() if k.startswith(NEW_ENV)}}


class Headers:
    """ASGI middleware: `x-swarmy` and `x-swarmy-agent` read as `x-swim` and `x-swim-agent`."""

    NAMES = {b"x-swarmy": b"x-swim", b"x-swarmy-agent": b"x-swim-agent"}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") in ("http", "websocket"):
            have = {k for k, _ in scope.get("headers", [])}
            extra = [(self.NAMES[k], v) for k, v in scope.get("headers", []) if k in self.NAMES and self.NAMES[k] not in have]
            if extra:
                scope = {**scope, "headers": [*scope["headers"], *extra]}
        await self.app(scope, receive, send)


# ---------------------------------------------------------------- the move

def dashed(path: str) -> str:
    """The name Claude Code gives a folder's conversations: its path, every character but letters and digits a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


POINTER = re.compile(r"(?<![\w.-])swarmy:(?=(?:call|thread|mail|doc)/)")
BRANCH = re.compile(r'("(?:branch|into|base)"\s*:\s*")swarmy/')
TEXT_MAX = 20 * 1024 * 1024  # a file bigger than this (mail kept whole) holds none of what is written again
SKIP = {"worktrees", "uploads", "projections", ".git", "mail", "directory", "skills"}


def _rewrite(text: str) -> str:
    text = text.replace("/.swarmy/", "/.swim/").replace('/.swarmy"', '/.swim"').replace("/.swarmy)", "/.swim)")
    return BRANCH.sub(r"\1swim/", POINTER.sub("swim:", text))


def _rewrite_tree(state: Path) -> int:
    n = 0
    for dirpath, dirs, files in os.walk(state):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in files:
            if not f.endswith((".json", ".md")):
                continue
            p = Path(dirpath) / f
            try:
                if p.is_symlink() or p.stat().st_size > TEXT_MAX:
                    continue
                text = p.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            new = _rewrite(text)
            if new != text:
                tmp = p.with_name(p.name + ".tmp")
                tmp.write_text(new, encoding="utf-8")
                os.replace(tmp, p)
                n += 1
    return n


def _move(old: Path, new: Path, links: list[str], said: list[str]) -> bool:
    """Rename a folder and leave a link at the old place. False when there is nothing to move."""
    if old.is_symlink() or not old.is_dir() or new.exists():
        return False
    os.rename(old, new)
    try:
        old.symlink_to(new.name if old.parent == new.parent else new)
        links.append(str(old))
    except OSError:  # a cloud drive may refuse links: the work goes on in the new place
        pass
    said.append(f"{old} -> {new}")
    return True


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _ignore_both(root: Path) -> None:
    exclude = root / ".git" / "info" / "exclude"
    if not (root / ".git").is_dir():
        return
    text = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    lines = text.split()
    more = [x for x in (".swim/", ".swarmy") if x not in lines]
    if more:
        exclude.parent.mkdir(exist_ok=True)
        exclude.write_text(text + ("" if text.endswith("\n") or not text else "\n") + "\n".join(more) + "\n", encoding="utf-8")


def _branches(root: Path, said: list[str]) -> None:
    for old in _git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/swarmy/").split():
        new = NEW + old[len(OLD):]
        if not _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{new}").strip():
            subprocess.run(["git", "branch", "-m", old, new], cwd=root, capture_output=True, timeout=60)
    trees = root / ".swim" / "worktrees"
    if trees.is_dir():
        paths = [str(p) for p in trees.iterdir() if p.is_dir() and not p.is_symlink()]
        if paths:
            _git(root, "worktree", "repair", *paths)
            said.append(f"{root}: branches renamed, {len(paths)} worktrees repaired")


def _conversations(pairs: list[tuple[str, str]], projects: Path, links: list[str], said: list[str]) -> None:
    """Rename each conversation folder under the longest old path it starts with, in one step."""
    pairs = sorted(((dashed(o), dashed(n)) for o, n in pairs), key=lambda p: -len(p[0]))
    for d in sorted(projects.iterdir()):
        if not d.is_dir() or d.is_symlink():
            continue
        for old, new in pairs:
            if d.name == old or d.name.startswith(old + "-"):
                _move(d, projects / (new + d.name[len(old):]), links, said)
                break


def migrate(force: bool = False) -> list[str]:
    """Move what is still under the old name. Returns one line per thing moved; nothing when all is moved already."""
    if (_done[0] or "PYTEST_CURRENT_TEST" in os.environ) and not force:  # a test never moves the owner's own
        return []
    _done[0] = True
    said: list[str] = []
    links: list[str] = []
    custom = os.environ.get("SWIM_HOME")
    new_home = Path(custom or "~/.swim").expanduser()
    old_home = Path("~/.swarmy").expanduser()
    projects = Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser() / "projects"
    try:
        if not custom:
            _move(old_home, new_home, links, said)
        config_path = new_home / "config.json"
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return said
        changed = False
        before = {w.get("id"): w.get("path", "") for w in config.get("workspaces", [])}
        for w in config.get("workspaces", []):
            if w.get("id") == "zero" and Path(w.get("path", "")) != new_home / "zero":
                w["path"], changed = str(new_home / "zero"), True
        if changed:
            config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        pairs = [(str(old_home), str(new_home))] if said else []  # the home moved: Zero's conversations with it
        for w in config.get("workspaces", []):
            root = Path(w.get("path", ""))
            try:
                moved = _move(root / ".swarmy", root / ".swim", links, said)
                if not moved and not (root / ".swim").is_dir():
                    continue
                _ignore_both(root)
                if moved:
                    n = _rewrite_tree(root / ".swim")
                    said.append(f"{w.get('id')}: {n} files written again")
                    _branches(root, said)
                    pairs.append((str(Path(before.get(w.get("id")) or root) / ".swarmy"), str(root / ".swim")))
            except OSError as e:  # a folder out of reach (a cloud drive): moved at a later start
                said.append(f"{w.get('id')}: not moved yet ({e})")
        if pairs and projects.is_dir():
            _conversations(pairs, projects, links, said)
        if links:
            kept = new_home / "legacy-links.json"
            try:
                before = json.loads(kept.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                before = []
            kept.write_text(json.dumps(sorted(set(before) | set(links)), indent=2) + "\n", encoding="utf-8")
    finally:
        for line in said:
            print(f"Renamed to Swim: {line}", file=sys.stderr, flush=True)
    return said


def tidy(working: bool) -> int:
    """Take the links at the old places away once no agent is working. Returns how many went."""
    kept = Path(os.environ.get("SWIM_HOME") or "~/.swim").expanduser() / "legacy-links.json"
    if working or not kept.exists():
        return 0
    try:
        links = json.loads(kept.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        links = []
    n = 0
    for link in links:
        p = Path(link)
        try:
            if p.is_symlink():
                p.unlink()
                n += 1
        except OSError:
            pass
    kept.unlink(missing_ok=True)
    return n
