"""Other software on this computer: open a workspace folder, or a thread's copy of it, in an app.

macOS only for now. Swim only asks the app to open the folder; it does not control the app.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import terminal

# Name shown in Swim, then the application's name on disk.
KNOWN = [("Finder", "Finder"), ("Terminal", "Terminal"), ("iTerm", "iTerm"), ("Ghostty", "Ghostty"), ("Warp", "Warp"),
         ("VS Code", "Visual Studio Code"), ("Cursor", "Cursor"), ("Zed", "Zed"), ("Sublime Text", "Sublime Text"),
         ("Xcode", "Xcode"), ("GitHub Desktop", "GitHub Desktop"), ("Tower", "Tower"), ("Fork", "Fork")]
ROOTS = ("/Applications", "/System/Applications", "/System/Applications/Utilities", "/System/Library/CoreServices",
         "~/Applications")


def installed() -> list[str]:
    """The known apps found on this computer."""
    if sys.platform != "darwin":
        return []
    return [name for name, app in KNOWN if any((Path(root).expanduser() / f"{app}.app").exists() for root in ROOTS)]


def open_in(wid: str, name: str, tid: str | None = None) -> dict:
    """Open the thread's worktree, or the workspace folder, in the app."""
    app = dict(KNOWN).get(name)
    if not app or name not in installed():
        raise ValueError(f"{name} is not installed on this computer.")
    cwd, _ = terminal.place(wid, tid)
    done = subprocess.run(["open", "-a", app, str(cwd)], capture_output=True, text=True, timeout=15)
    if done.returncode:
        raise ValueError(done.stderr.strip() or f"{name} did not open.")
    return {"ok": True, "path": str(cwd)}
