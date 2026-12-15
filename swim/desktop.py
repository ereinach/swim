"""The desktop window: Swim in a window of its own, with a browser pane beside it.

The window is an Electron shell around the web app (`desktop/`, plain JavaScript, nothing to build).
The server stays a separate process, so "Restart Swim" and agents behave exactly as in the browser:

- if Swim is already running on the port, the window attaches to it;
- otherwise this starts the server, and stops it when the window closes
  (agents and terminals are detached and keep going).

On a Mac, closing the window leaves Swim in the menu bar and the Dock; it ends when the owner quits it.

Or it shows a Swim on another machine (private/docs/HOSTING.md): `swim app --server https://box.tailnet.ts.net --token <it>`
remembers both in `$SWIM_HOME/desktop.json` (`--server local` forgets them), and then starts no server here.

Needs Node, and Electron installed once: `npm install --prefix desktop`. A thread's worktree
has no `desktop/node_modules` (git ignores it), so there the Electron of the main folder is used.
"""
from __future__ import annotations

import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

SHELL = Path(__file__).resolve().parent.parent / "desktop"


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def find_electron(shell: Path = SHELL) -> Path | None:
    """Electron in this checkout's `desktop/`, else in the main checkout's when this is a worktree."""
    roots = [shell.parent]
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=shell.parent,
                                capture_output=True, text=True, timeout=5).stdout.strip()
        if common:
            roots.append(Path(common).parent)
    except (OSError, subprocess.SubprocessError):
        pass
    for root in roots:
        electron = root / "desktop" / "node_modules" / ".bin" / "electron"
        if electron.exists():
            return electron
    return None


def name_it(electron: Path) -> None:
    """On a Mac the menu bar shows the name written inside Electron's own app, "Electron": write ours there."""
    info = electron.resolve().parent / "dist" / "Electron.app" / "Contents" / "Info.plist"
    try:
        with open(info, "rb") as f:
            plist = plistlib.load(f)
        if plist.get("CFBundleName") == "Swim":
            return
        plist["CFBundleName"] = plist["CFBundleDisplayName"] = "Swim"
        with open(info, "wb") as f:
            plistlib.dump(plist, f)
    except (OSError, ValueError):
        pass  # the window still opens, under Electron's name


def _kept() -> Path:
    return Path(os.environ.get("SWIM_HOME", "~/.swim")).expanduser() / "desktop.json"


def remote(server: str | None = None, token: str | None = None) -> dict:
    """The Swim on another machine this window shows, {"server", "token"}, or {} for this computer's.
    A server or token given is remembered; "local" forgets them."""
    path = _kept()
    try:
        kept = json.loads(path.read_text())
    except (OSError, ValueError):
        kept = {}
    if server is not None or token is not None:
        if server and server.strip().lower() == "local":
            kept = {}
        else:
            kept = {**kept, **({"server": server.strip().rstrip("/")} if server else {}), **({"token": token.strip()} if token else {})}
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # it holds the owner token
        with os.fdopen(fd, "w") as f:
            json.dump(kept, f, indent=2)
    return kept if kept.get("server") else {}


SWITCH = 75  # the window's exit code when the tray asked to show another Swim: it is started again with the new choice


def autostart(on: bool) -> str:
    """Open the desktop window at login (`swim app --autostart on|off`): a Login Item on a Mac (a LaunchAgent), an
    autostart entry elsewhere. It runs `swim app`, which shows the remembered server. Returns the file it wrote or removed."""
    command = [sys.executable, "-m", "swim", "app", "--update"]
    if sys.platform == "darwin":
        path = Path("~/Library/LaunchAgents/swim.app.plist").expanduser()
        body = plistlib.dumps({"Label": "swim.app", "ProgramArguments": command, "RunAtLoad": True,
                               "WorkingDirectory": str(SHELL.parent), "EnvironmentVariables": {"PATH": os.environ.get("PATH", "")}})
    else:
        path = Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser() / "autostart" / "swim.desktop"
        body = ("[Desktop Entry]\nType=Application\nName=Swim\nExec=" + " ".join(f'"{c}"' for c in command) + "\n").encode()
    if on:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    else:
        path.unlink(missing_ok=True)
    return str(path)


def update() -> str:
    """Bring this checkout up to date from its repo before the window opens (`swim app --update`): a fast-forward pull,
    which changes nothing it cannot merge cleanly, then the window's own packages when the pull changed them (Python's are
    `uv run`'s). Never stops the window: offline or diverged, it opens as it is."""
    root = SHELL.parent

    def head() -> str:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=10).stdout.strip()
    try:
        before = head()
        done = subprocess.run(["git", "pull", "--ff-only"], cwd=root, capture_output=True, text=True, timeout=60)
        said = (done.stdout.strip() or done.stderr.strip()).splitlines()
        after = head()
        if before and after and before != after and subprocess.run(
                ["git", "diff", "--quiet", before, after, "--", "desktop/package.json", "desktop/package-lock.json"],
                cwd=root, timeout=10).returncode == 1 and shutil.which("npm"):
            subprocess.run(["npm", "install", "--prefix", str(SHELL)], capture_output=True, timeout=600)
            said.append("the window's packages installed again")
        return said[-1] if said else "no answer from git"
    except (OSError, subprocess.SubprocessError) as e:
        return f"not updated ({e})"


LAUNCHER = Path("~/Applications/Swim.app").expanduser()


def install(at: Path = LAUNCHER) -> str:
    """Swim.app, the launcher (`swim app --install`, Mac only): opened from Launchpad, Spotlight or the Dock, it updates
    this checkout and opens the window (`swim app --update`), or shows the one already open (one window per profile,
    main.js). It holds no Swim of its own: a script that runs this folder's, with the PATH it was made with, then ends.
    What it says goes to ~/Library/Logs/Swim.log. Made again by the same command, to move it to another checkout."""
    if sys.platform != "darwin":
        sys.exit("Swim.app is for a Mac. Elsewhere: swim app --autostart on")
    uv = shutil.which("uv")
    run = [uv, "run", "swim", "app", "--update"] if uv else [sys.executable, "-m", "swim", "app", "--update"]
    q = lambda s: "'" + str(s).replace("'", "'\\''") + "'"  # noqa: E731  a shell word
    contents = at / "Contents"
    shutil.rmtree(at, ignore_errors=True)
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    script = contents / "MacOS" / "swim"
    script.write_text("#!/bin/sh\n# Swim's launcher, made by `swim app --install`: updates Swim, opens its window, and ends.\n"
                      f"cd {q(SHELL.parent)} || exit 1\nexport PATH={q(os.environ.get('PATH', '/usr/bin:/bin'))}\n"
                      'log="$HOME/Library/Logs/Swim.log"\necho "== $(date)" >> "$log"\n'
                      f"nohup {' '.join(q(c) for c in run)} >> \"$log\" 2>&1 &\n")
    script.chmod(0o755)
    icon = _icns(contents / "Resources" / "Swim.icns")
    with open(contents / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleName": "Swim", "CFBundleDisplayName": "Swim", "CFBundleIdentifier": "app.swim.launcher",
                       "CFBundleExecutable": "swim", "CFBundlePackageType": "APPL", "CFBundleShortVersionString": "1.0",
                       "CFBundleVersion": "1", **({"CFBundleIconFile": "Swim"} if icon else {}),
                       # the launcher has no Dock icon of its own while it runs: the window has one
                       "LSUIElement": True, "LSMinimumSystemVersion": "11.0"}, f)
    subprocess.run(["touch", str(at)])  # Finder and the Dock read the icon again
    return str(at)


def _icns(out: Path) -> bool:
    """desktop/icon.png made a Mac icon, with the Mac's own sips and iconutil. False when it cannot be."""
    src = SHELL / "icon.png"
    if not src.exists() or not (shutil.which("sips") and shutil.which("iconutil")):
        return False
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        sets = Path(tmp) / "Swim.iconset"
        sets.mkdir()
        try:
            for size in (16, 32, 128, 256, 512):
                for scale in (1, 2):
                    name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
                    subprocess.run(["sips", "-z", str(size * scale), str(size * scale), str(src), "--out", str(sets / name)],
                                   capture_output=True, check=True, timeout=30)
            subprocess.run(["iconutil", "-c", "icns", str(sets), "-o", str(out)], capture_output=True, check=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return False
    return True


def main(port: int, dev: bool = False, server_url: str | None = None, token: str | None = None, pull: bool = False) -> None:
    if pull:
        print(f"Update: {update()}", file=sys.stderr)
    electron = find_electron()
    if electron is None:
        sys.exit(f"The desktop window needs Electron, installed once with: npm install --prefix {SHELL}")
    name_it(electron)
    while True:
        env = {**os.environ, "SWIM_PORT": str(port), **({"SWIM_DEV": "1"} if dev else {})}
        far = remote(server_url, token)
        server_url = token = None  # given once: after a switch from the tray, what it kept is read
        if far:
            env.update(SWIM_SERVER=far["server"], SWIM_TOKEN=far.get("token", ""))
            print(f"Showing the Swim at {far['server']}", file=sys.stderr)
        server = None
        if not far and not listening(port):
            server = subprocess.Popen([sys.executable, "-m", "swim", "serve"], env=env)
            for _ in range(100):
                if listening(port) or server.poll() is not None:
                    break
                time.sleep(0.1)
        elif dev and not far:
            print("Swim is already running: start that server with --dev for the page to reload itself.", file=sys.stderr)
        try:
            code = subprocess.run([str(electron), str(SHELL)], env=env).returncode
        except KeyboardInterrupt:
            code = 0
        finally:
            if server and server.poll() is None:
                server.terminate()
        if code != SWITCH:
            return
