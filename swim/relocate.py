"""Moving Swim to another machine (private/docs/HOSTING.md): its folders copied over under another path.

`swim relocate /Users/me /home/me` then makes what names the old paths name the new ones:

- the workspaces' folders in `$SWIM_HOME/config.json` (Zero always lives in `$SWIM_HOME/zero`);
- each folder's git worktrees, the threads' copies (`git worktree repair`);
- Claude Code's saved conversations, kept per folder in `~/.claude/projects/<the folder's path, dashed>/`,
  so a thread carries on its conversation on the new machine.

Run it once, Swim stopped. Safe to run twice. Standard library only.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from . import store


def dashed(path: str) -> str:
    """The name Claude Code gives a folder's conversations: its path, every character but letters and digits a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def _moved(path: str, old: str, new: str) -> str:
    return new + path[len(old):] if path == old or path.startswith(old.rstrip("/") + "/") else path


def relocate(old: str, new: str, claude: Path | None = None) -> list[str]:
    """Rewrite the old paths as new ones. Returns one line per change, for the owner to read."""
    old, new = old.rstrip("/"), new.rstrip("/")
    said: list[str] = []
    path = store.home() / "config.json"
    config = store.read_json(path, {})
    for w in config.get("workspaces", []):
        moved = str(store.home() / "zero") if w.get("id") == "zero" else _moved(w.get("path", ""), old, new)
        if moved != w.get("path"):
            said.append(f"{w.get('id')}: {w.get('path')} -> {moved}")
            w["path"] = moved
    store.write_json(path, config)
    for w in config.get("workspaces", []):
        folder = Path(w["path"])
        worktrees = folder / ".swim" / "worktrees"
        if (folder / ".git").exists() and worktrees.is_dir():
            trees = [str(p) for p in worktrees.iterdir() if p.is_dir()]
            if trees:
                subprocess.run(["git", "worktree", "repair", *trees], cwd=folder, capture_output=True, timeout=60)
                said.append(f"{w.get('id')}: {len(trees)} worktrees repaired")
    projects = claude or Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser() / "projects"
    if projects.is_dir():
        was, now = dashed(old), dashed(new)
        for d in sorted(projects.iterdir()):
            if d.is_dir() and (d.name == was or d.name.startswith(was + "-")):
                target = projects / (now + d.name[len(was):])
                if not target.exists():
                    d.rename(target)
                    said.append(f"conversations: {d.name} -> {target.name}")
    return said
