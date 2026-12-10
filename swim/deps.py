"""What a thread's worktree lacks: git carries only tracked files, so a new worktree has no installed dependencies and
no `.env`, and each thread would install again (slow dev servers, a dead start). `bring` gives it what the folder has:

- `node_modules` (at the root and in packages up to two levels down) as a link to the folder's, only when the worktree's
  lockfile is the folder's: a branch that changes its dependencies keeps its own, and installs.
- `.env` files that git ignores (a secret is never copied into a tracked place), copied when missing, never overwritten.

Safe to run again and again: it only adds what is missing. Standard library only.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

LOCKS = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb", "npm-shrinkwrap.json")
SKIP = {".git", ".swim", "node_modules", "__pycache__", "venv", ".venv", "dist", "build", "target", ".next"}


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)


def _ignored(root: Path, rel: str) -> bool:
    return _git(root, "check-ignore", "-q", "--no-index", rel).returncode == 0


def _same_lock(root: Path, wt: Path, rel: Path) -> bool:
    """The worktree's lockfile for this package is the folder's (looked for in the package, then at the root)."""
    for base in (rel, Path(".")):
        for name in LOCKS:
            a, b = root / base / name, wt / base / name
            if a.is_file() and b.is_file():
                return a.read_bytes() == b.read_bytes()
    return False


def _exclude(root: Path) -> None:
    """A link is not a directory to git: `node_modules/` in a .gitignore would not match it, and a commit would take it."""
    out = _git(root, "rev-parse", "--git-common-dir")
    if out.returncode != 0:
        return
    path = (root / out.stdout.strip() / "info" / "exclude").resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if "node_modules" not in text.split():
        path.write_text(text + ("" if text.endswith("\n") or not text else "\n") + "node_modules\n", encoding="utf-8")


def bring(root: Path, wt: Path) -> list[str]:
    """Give the worktree `wt` the dependencies and .env files of the folder `root`. Returns what it added."""
    added: list[str] = []
    if root == wt or not (wt / ".git").exists():
        return added
    try:
        for here, dirs, files in os.walk(root):
            rel = Path(here).relative_to(root)
            if len(rel.parts) > 2:
                dirs[:] = []
                continue
            if "node_modules" in dirs and (root / rel / "node_modules").is_dir() and not (root / rel / "node_modules").is_symlink():
                target, link = root / rel / "node_modules", wt / rel / "node_modules"
                if (wt / rel).is_dir() and not link.exists() and not link.is_symlink() and _same_lock(root, wt, rel) \
                        and _ignored(root, str(rel / "node_modules")):
                    _exclude(root)
                    link.symlink_to(target, target_is_directory=True)
                    added.append(str(rel / "node_modules"))
            for name in files:
                if name == ".env" or name.startswith(".env."):
                    src, dst = root / rel / name, wt / rel / name
                    if src.is_file() and not dst.exists() and (wt / rel).is_dir() and _ignored(root, str(rel / name)):
                        shutil.copy2(src, dst)
                        added.append(str(rel / name))
            dirs[:] = [d for d in dirs if d not in SKIP]
    except OSError:
        pass  # a folder that vanished or a link that cannot be made: the launch's own install covers it
    return added
