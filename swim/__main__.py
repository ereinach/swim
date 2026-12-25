"""Command line: `swim` starts the app, `swim app` opens it in a desktop window,
`swim add <folder>` makes a workspace, `swim token` prints the link a remote browser signs in with,
`swim install avalanche` adds an optional skill, `swim browser install` gives a Swim on an always-on machine a browser of its own."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main() -> None:
    from . import confine
    confine.lean()  # before any thread starts
    parser = argparse.ArgumentParser(prog="swim", description=__doc__)
    sub = parser.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="start the app (default)")
    serve.add_argument("--port", type=int, default=None)
    serve.add_argument("--dev", action="store_true", help="reload the page when the web app changes")
    serve.add_argument("--bind", default=None, help="the address to listen on (default 127.0.0.1); see private/docs/HOSTING.md")
    window = sub.add_parser("app", help="open Swim in a desktop window")
    window.add_argument("--port", type=int, default=None)
    window.add_argument("--dev", action="store_true", help="reload the page when the web app changes")
    window.add_argument("--server", default=None, help="show the Swim at this address (remembered; 'local' for this computer's)")
    window.add_argument("--token", default=None, help="the owner token of that server (`swim token` there)")
    window.add_argument("--autostart", choices=["on", "off"], default=None, help="open the window at login (or stop doing so)")
    window.add_argument("--update", action="store_true", help="pull this checkout from its repo before opening (the login launch does)")
    window.add_argument("--install", action="store_true", help="make Swim.app in ~/Applications: a double click updates Swim and opens it (Mac)")
    window.add_argument("--prepare", action="store_true", help=argparse.SUPPRESS)  # Swim.app's, before its window opens
    add = sub.add_parser("add", help="make a workspace from a folder")
    add.add_argument("folder")
    add.add_argument("--name")
    sub.add_parser("list", help="list workspaces")
    move = sub.add_parser("relocate", help="after copying Swim to another machine, point its old paths at the new ones")
    move.add_argument("old", help="the old prefix, e.g. /Users/me")
    move.add_argument("new", help="the new prefix, e.g. /home/me")
    tok = sub.add_parser("token", help="print the link that signs a browser in to this Swim from another device")
    tok.add_argument("url", nargs="?", default="", help="the address it is reached at, e.g. https://box.tailnet.ts.net")
    own = sub.add_parser("browser", help="the server's own browser, where agents act when the desktop window is closed")
    own.add_argument("what", choices=["install", "check"], help="install: fetch its Chromium; check: open a page with it")
    extra = sub.add_parser("install", help="add an optional skill every agent gets (avalanche: building workflows)")
    extra.add_argument("what", choices=["avalanche"])
    args = parser.parse_args()

    from . import store

    if args.command == "add":
        store.init()
        ws = store.add_workspace(args.folder, args.name)
        print(f"{ws['num']} {ws['name']}  {ws['path']}")
        return
    if args.command == "relocate":
        from . import relocate
        store.init()
        for line in relocate.relocate(args.old, args.new) or ["Nothing named the old paths."]:
            print(line)
        return
    if args.command == "token":
        from . import remote
        print(remote.link(args.url))
        print(f"The desktop window on another computer: swim app --server <this address> --token {remote.token()}", file=sys.stderr)
        return
    if args.command == "install":
        from . import agents
        store.init()
        try:
            folder = agents.install_extra(args.what)
        except ValueError as why:
            sys.exit(str(why))
        print(f"Installed {args.what} in {folder}. Every agent gets it from its next turn; it is kept up to date daily.")
        return
    if args.command == "browser":
        from . import headless
        if not headless.ready():
            sys.exit("Playwright is not installed. From Swim's folder: uv sync --extra browser   (or: pip install playwright)")
        if args.what == "install":
            import subprocess
            code = subprocess.call([sys.executable, "-m", "playwright", "install", "chromium"])
            if code == 0:
                print("Chromium is there. On Linux it also needs a few system libraries, once:\n"
                      f"  sudo {sys.executable} -m playwright install-deps chromium\nThen: swim browser check")
            sys.exit(code)
        store.init()
        try:
            got = headless.ask("zero", {"do": "open", "url": "https://example.com"})
        except RuntimeError as why:
            sys.exit(str(why))
        print(f"The server's browser works: it opened {got.get('url')} ({got.get('title')}).")
        return
    if args.command == "list":
        store.init()
        for ws in store.workspaces():
            print(f"{ws['num']} {ws['name']}  {ws['path']}")
        return

    if getattr(args, "port", None):
        os.environ["SWIM_PORT"] = str(args.port)
    if getattr(args, "bind", None):
        os.environ["SWIM_BIND"] = args.bind
    if getattr(args, "dev", False):
        os.environ["SWIM_DEV"] = "1"
    os.chdir(Path(__file__).resolve().parent.parent)  # so a restart finds the package
    if args.command == "app":
        from . import desktop
        if args.autostart:
            print(("Swim opens at login: " if args.autostart == "on" else "Removed: ") + desktop.autostart(args.autostart == "on"))
            return
        if args.prepare:
            desktop.prepare(int(os.environ.get("SWIM_PORT", "4747")))
            return
        if args.install:
            print("Made " + desktop.install() + ": open it from Launchpad or Spotlight, or drag it to the Dock.")
            return
        return desktop.main(int(os.environ.get("SWIM_PORT", "4747")), args.dev, args.server, args.token, args.update)
    import uvicorn
    from . import server

    from . import remote
    where = remote.bind()
    if where not in ("127.0.0.1", "localhost", "::1", "0.0.0.0", "::"):
        sys.exit(f"Bind 0.0.0.0, not {where}: agents reach Swim at 127.0.0.1. Better, keep 127.0.0.1 and use Tailscale Serve (private/docs/HOSTING.md).")
    print(f"Swim is running at http://{where}:{server.PORT}", file=sys.stderr)
    if where not in ("127.0.0.1", "localhost", "::1"):
        print("Reachable from the network: a browser there signs in once with the link `swim token` prints.", file=sys.stderr)
        remote.token()
    import faulthandler
    import signal
    if hasattr(signal, "SIGUSR1"):  # `kill -USR1 <pid>`: what every thread of the server is doing, in its log; a server
        faulthandler.register(signal.SIGUSR1, all_threads=True)  # that drags is read this way, with no tool to install
    # proxy_headers off: uvicorn would take the caller from X-Forwarded-For, and a request through Tailscale Serve
    # would no longer show that it came from this machine, which remote.owner needs to trust its login.
    uvicorn.run(server.app, host=where, port=server.PORT, log_level="warning", proxy_headers=False,
                timeout_graceful_shutdown=2)  # the pages' open streams (pulse.py) must not hold a stop back


if __name__ == "__main__":
    main()
