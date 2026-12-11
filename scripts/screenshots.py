#!/usr/bin/env python3
"""The README's screenshots, taken on a made-up world, never on the owner's data.

    uv run --with playwright python scripts/screenshots.py            all of them, into docs/images/
    uv run --with playwright python scripts/screenshots.py --keep     and leave the demo Swim running to look around

What it does:
1. Makes a throwaway home in a temporary folder: its own HOME, its own SWIM_HOME, no `claude` or `codex` on the PATH (no
   agent ever runs, no model is called), no Composio key (no account is reached). Your own Swim is never read.
2. Writes the demo world into it (scripts/demo/world.py: four projects, people, threads, mail, a calendar).
3. Starts a second Swim on it, on its own port, and opens each screen in a headless Chromium, light and dark.
4. Refuses any page whose text holds a word of your publish blocklist (`~/.swim/publish-blocklist`): a last guard
   in case something real slipped into the world.
5. Saves `docs/images/<screen>-light.png` and `-dark.png`, then stops that Swim and deletes the folder.

Playwright is not a dependency of Swim: `uv run --with playwright` brings it for this run only. The first time, its
browser: `uv run --with playwright python -m playwright install chromium`.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images"
BLOCKLIST = Path.home() / ".swim" / "publish-blocklist"
DESKTOP = {"width": 1440, "height": 900}
PHONE = {"width": 390, "height": 844}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def environment(home: Path, port: int) -> dict:
    """A world apart: nothing of the owner's (HOME, SWIM_HOME, keys) and no agent to run."""
    path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                           if not any((Path(p) / name).exists() for name in ("claude", "codex")))
    keep = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL", "TZ", "TMPDIR", "SYSTEMROOT")}
    return {**keep, "PATH": path, "HOME": str(home), "SWIM_HOME": str(home / ".swim"), "SWIM_PORT": str(port),
            "GIT_AUTHOR_NAME": "Demo", "GIT_AUTHOR_EMAIL": "demo@example.com",
            "GIT_COMMITTER_NAME": "Demo", "GIT_COMMITTER_EMAIL": "demo@example.com"}


def blocklist() -> list[re.Pattern]:
    if not BLOCKLIST.is_file():
        print(f"No blocklist at {BLOCKLIST}: the pages are not scanned for private words.")
        return []
    lines = [ln.split("#", 1)[0].strip() for ln in BLOCKLIST.read_text().splitlines()]
    return [re.compile(ln, re.I) for ln in lines if ln]


def wait(url: str, seconds: int = 60) -> None:
    end = time.time() + seconds
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=5).read()
            return
        except OSError:
            time.sleep(0.5)
    raise SystemExit(f"The demo Swim did not answer at {url}.")


def screens(ids: dict) -> list[dict]:
    """Each screen: its name, where it is, the size of the window, and what to wait for."""
    crumb = ids["threads"]["preorder"][1]
    monday = (date.today() - timedelta(days=date.today().weekday())).isoformat()
    maya = ids["people"]["Maya Lindqvist"]
    return [
        {"name": "thread", "path": f"/#/w/crumb/t/{crumb}", "size": DESKTOP, "top": ".msg.you"},
        {"name": "inbox", "path": "/#/w/zero", "size": DESKTOP},
        {"name": "dashboard", "path": "/#/w/zero/dashboard", "size": DESKTOP},
        {"name": "knowledge", "path": "/#/w/crumb/knowledge/index%2Fholiday-season.md", "size": DESKTOP},
        {"name": "people", "path": f"/#/w/zero/people/{maya}", "size": DESKTOP},
        {"name": "calendar", "path": f"/#/w/zero/calendar/{monday}", "size": DESKTOP},
        {"name": "phone", "path": f"/m#/w/atelier/t/{ids['threads']['fjell'][1]}", "size": PHONE, "phone": True, "top": ".msg.you"},
    ]


def shoot(base: str, ids: dict, only: set[str], words: list[re.Pattern]) -> list[str]:
    from playwright.sync_api import sync_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    made, leaks = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for mode in ("light", "dark"):
            for sc in screens(ids):
                if only and sc["name"] not in only:
                    continue
                ctx = browser.new_context(viewport=sc["size"], device_scale_factor=2, color_scheme=mode,
                                          is_mobile=bool(sc.get("phone")), has_touch=bool(sc.get("phone")))
                # light or dark; the board over a week; every workspace visited lately, so each opens on Home
                ctx.add_init_script(f"localStorage.setItem('mode', '{mode}'); localStorage.setItem('dashrange', 'week');"
                                    "localStorage.setItem('visited', JSON.stringify(Object.fromEntries("
                                    "['zero','crumb','atelier','spoke','tally'].map((w) => [w, Date.now()]))));")
                page = ctx.new_page()
                page.goto(base + sc["path"])
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(2500)  # the pulse's first refresh, the projector, the fonts
                if sc.get("top"):  # the conversation from where it starts, not its end
                    page.locator(sc["top"]).first.evaluate(
                        "(e) => { e.scrollIntoView({block: 'start'}); let p = e.parentElement;"
                        " while (p && p.scrollHeight <= p.clientHeight) p = p.parentElement;"
                        " (p || document.scrollingElement).scrollBy(0, -70); }")
                    page.wait_for_timeout(500)
                text = page.inner_text("body")
                for w in words:
                    if w.search(text):
                        leaks.append(f"{sc['name']}: a blocklisted word ({w.pattern})")
                out = OUT / f"{sc['name']}-{mode}.png"
                page.screenshot(path=str(out))
                made.append(str(out.relative_to(ROOT)))
                ctx.close()
        browser.close()
    if leaks:
        for f in made:
            (ROOT / f).unlink(missing_ok=True)
        raise SystemExit("Refused, nothing saved:\n  " + "\n  ".join(leaks))
    return made


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*", default=[], help="only these screens (thread, inbox, dashboard, …)")
    ap.add_argument("--keep", action="store_true", help="leave the demo Swim running and its folder in place")
    args = ap.parse_args()
    words = blocklist()  # read from the owner's real home, before anything changes
    root = Path(tempfile.mkdtemp(prefix="swim-demo-"))
    home = root / "home"
    home.mkdir()
    port = free_port()
    env = environment(home, port)
    server = None
    try:
        built = subprocess.run([sys.executable, str(ROOT / "scripts" / "demo" / "world.py"), str(root)], cwd=ROOT,
                               env={**env, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True)
        if built.returncode:
            raise SystemExit("The demo world could not be built:\n" + built.stderr[-3000:])
        ids = json.loads(built.stdout.strip().splitlines()[-1])
        log = open(root / "server.log", "w")
        server = subprocess.Popen([sys.executable, "-m", "swim", "serve", "--port", str(port)], cwd=ROOT, env=env,
                                  stdout=log, stderr=subprocess.STDOUT)
        base = f"http://127.0.0.1:{port}"
        wait(base + "/")
        wait(base + "/api/ws/zero/mail?panel=primary&limit=200")  # sorts the Inbox once, before the page asks
        for f in shoot(base, ids, set(args.only), words):
            print("Saved", f)
        if args.keep:
            print(f"The demo Swim runs at {base} (its folder: {root}). Ctrl+C stops it.")
            server.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if server:
            server.terminate()
            server.wait(timeout=20)
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
