"""The server's own browser: where the pilot acts when the desktop window is closed (pilot.py).

A Chromium with no screen, driven through Playwright. It is optional: `uv sync --extra browser`, then
`swim browser install` (private/docs/HOSTING.md). Without it Swim runs as before, and the pilot says the desktop app is
not open.

Each workspace gets its own profile, made when it is first asked for and signed in with the sites that workspace
shares (signins.py), and nothing else. It reads and clicks as the desktop pane does: what runs in the page is the
same text (page.js), and the same rules hold (a final click waits for the owner, no password typed). After each
thing it does, what it holds for the shared sites is kept (`signins.took`), to go back to the Mac. A page that asks
for a password on a shared site is said (`signins.wanted`): the owner signs in again on their computer.

Playwright's objects belong to the thread that made them: one worker thread holds the browser and does one thing
at a time, the callers wait their turn. A profile unused for `IDLE` seconds is closed, and the browser with the last.

Imports Playwright only when the browser is first asked for.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import queue
import tempfile
import threading
import time
from pathlib import Path

from . import signins

IDLE = 300  # seconds a workspace's profile is kept open after its last use
WAIT = 90  # seconds a caller waits for its turn and its answer
LOAD = 30000  # milliseconds a page has to load
KEYS = {"enter": "Enter", "tab": "Tab", "escape": "Escape", "esc": "Escape", "space": "Space", "backspace": "Backspace",
        "up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft", "right": "ArrowRight", "pageup": "PageUp",
        "pagedown": "PageDown", "home": "Home", "end": "End"}
SIGN_IN = "This page asks for a password, and the owner's computer is off: stop here and say so. The owner signs in again in this workspace's browser on their computer; the sign-in then comes back here."
INSTALL = "The server's browser is not ready: run `swim browser install` on the server, and on Linux the `install-deps` command it then names (private/docs/HOSTING.md)."

_jobs: queue.Queue = queue.Queue()
_start = threading.Lock()
_worker: threading.Thread | None = None


def ready() -> bool:
    """Whether this Swim has a browser of its own (Playwright is installed)."""
    try:
        return importlib.util.find_spec("playwright") is not None
    except (ImportError, ValueError):
        return False


def _in_page(call: str) -> str:
    """page.js is written as a module for the desktop app: in a page, it is given a `module` of its own."""
    src = (Path(__file__).parent / "page.js").read_text(encoding="utf-8")
    return f"(() => {{ const module = {{ exports: {{}} }};\n{src}\nconst P = module.exports; return {call}; }})()"


class _Tab:
    """One workspace's profile and the page it is on."""

    def __init__(self, browser, wid: str):
        state, agent = signins.for_browser(wid)
        self.wid, self.logs, self.used = wid, [], time.time()
        self.context = browser.new_context(storage_state=state, user_agent=agent or None, viewport={"width": 1280, "height": 900})
        self.context.on("page", self._watch)  # a link to a new tab: the pilot follows it, as the pane does
        self.page = self.context.new_page()

    def _watch(self, page) -> None:
        self.page = page
        page.on("console", lambda m: self._said(m))

    def _said(self, m) -> None:
        try:
            self.logs.append({"level": {"warning": "warning", "error": "error"}.get(m.type, "info"), "message": str(m.text)[:500],
                              "source": (m.location or {}).get("url", "")})
            del self.logs[:-200]
        except Exception:  # noqa: BLE001  (a console line is never worth a failed command)
            pass

    def settle(self) -> None:
        """Wait for the page to come to rest: what a click set off has loaded."""
        self.page.wait_for_timeout(350)
        try:
            self.page.wait_for_load_state("load", timeout=15000)
        except Exception:  # noqa: BLE001  (a page that never rests is still read)
            pass
        self.page.wait_for_timeout(250)

    def look(self) -> dict:
        got = self.page.evaluate(_in_page("P.look()"))
        errors = [line for line in self.logs if line["level"] == "error"][-5:]
        if errors:
            got["errors"] = errors
        return got

    def run(self, cmd: dict) -> dict:
        do, page = cmd.get("do"), self.page
        if do == "open":
            url = str(cmd.get("url") or "")
            if not url.lower().startswith(("http://", "https://")):
                return {"error": "An address starts with http:// or https://"}
            self.logs.clear()
            try:
                page.goto(url, wait_until="load", timeout=LOAD)
            except Exception as why:  # noqa: BLE001  (said to the agent: a slow page is still there to read)
                if not page.url.lower().startswith("http"):
                    return {"error": f"This page did not load: {str(why).splitlines()[0][:200]}"}
            self.settle()
            return self.look()
        if not page.url.lower().startswith(("http://", "https://")):
            return {"error": "No page is open: open an address first."}
        if do == "read":
            return self.look()
        if do == "console":
            most = max(1, min(200, int(cmd.get("most") or 50)))
            logs = [line for line in self.logs if not cmd.get("serious") or line["level"] != "info"]
            return {"url": page.url, "logs": logs[-most:]}
        if do == "back":
            page.go_back(timeout=LOAD)
            self.settle()
            return self.look()
        if do == "shot":
            folder = Path(tempfile.gettempdir()) / "swim-shots"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"page-{int(time.time() * 1000)}.png"
            page.screenshot(path=str(path))
            return {"path": str(path), "url": page.url}
        if do == "view":
            size = page.viewport_size or {"width": 1280, "height": 800}
            jpg = page.screenshot(type="jpeg", quality=60)
            return {"image": base64.b64encode(jpg).decode(), "width": size["width"], "height": size["height"],
                    "url": page.url, "title": page.title()}
        if do == "tap":
            size = page.viewport_size or {"width": 1280, "height": 800}
            page.mouse.click(float(cmd["x"]) * size["width"], float(cmd["y"]) * size["height"])
            self.settle()
            return {"url": page.url}
        if do == "scroll":
            page.mouse.wheel(0, max(-3000, min(3000, float(cmd.get("dy") or 0))))
            page.wait_for_timeout(150)
            return {"url": page.url}
        if do == "type":
            if page.evaluate("document.activeElement && document.activeElement.type === 'password'"):
                return {"error": "A password is typed by the owner on their computer, never here."}
            page.keyboard.insert_text(str(cmd.get("text") or ""))
            return {"url": page.url}
        if do == "press":
            key = KEYS.get(str(cmd.get("key") or "").lower())
            if not key:
                return {"error": "key: one of Enter, Tab, Escape, Space, Backspace, Up, Down, Left, Right, PageUp, PageDown, Home, End"}
            if key == "Enter" and not cmd.get("sure") and page.evaluate(_in_page("P.enterSends()")):
                return {"final": "Press Enter, which may send the form", "url": page.url}
            page.keyboard.press(key)
            self.settle()
            return self.look()
        got = page.evaluate(_in_page(f"P.touch({json.dumps(cmd)}, P.FINAL.source, P.STEP.source)"))
        if got.get("final"):
            return {"final": got["final"], "why": got.get("why", ""), "url": page.url}
        if got.get("error"):
            return got
        self.settle()
        return self.look()

    def act(self, cmd: dict) -> dict:
        """One command, then what follows from it: the sign-ins kept, a sign-in page said."""
        self.used = time.time()
        got = self.run(cmd)
        got["where"] = "server"
        if any(p.get("kind") == "password" for p in got.get("parts") or []):
            got["signin"] = SIGN_IN
            of = signins.site(got.get("url", ""))
            if of and signins.load(self.wid, of):
                signins.wanted(self.wid, of)
        self.keep()
        return got

    def keep(self) -> None:
        try:
            signins.took(self.wid, self.context.storage_state())
        except Exception:  # noqa: BLE001  (a page mid-load: kept at the next thing it does)
            pass

    def close(self, keep: bool = True) -> None:
        if keep:
            self.keep()
        try:
            self.context.close()
        except Exception:  # noqa: BLE001
            pass


def _work() -> None:
    """The worker: holds Playwright, the browser and each workspace's tab, and does the jobs one at a time."""
    play = browser = None
    tabs: dict[str, _Tab] = {}

    def tab(wid: str) -> _Tab:
        nonlocal play, browser
        if wid in tabs:
            return tabs[wid]
        try:
            if play is None:
                from playwright.sync_api import sync_playwright
                play = sync_playwright().start()
            if browser is None or not browser.is_connected():
                browser = play.chromium.launch(headless=True)
        except Exception as why:  # noqa: BLE001  (not installed, or its Chromium not fetched yet)
            raise RuntimeError(f"{INSTALL} ({str(why).splitlines()[0][:160]})") from None
        tabs[wid] = _Tab(browser, wid)
        return tabs[wid]

    while True:
        try:
            job = _jobs.get(timeout=30)
        except queue.Empty:
            job = None
        if job:
            fn, box = job
            try:
                box["got"] = fn(tab, tabs)
            except Exception as why:  # noqa: BLE001  (given to the caller, the worker goes on)
                box["error"] = str(why).splitlines()[0][:300] if str(why) else type(why).__name__
            box["done"].set()
        for wid in [w for w, t in tabs.items() if time.time() - t.used > IDLE]:
            tabs.pop(wid).close()
        if browser is not None and not tabs:
            try:
                browser.close()
            except Exception:  # noqa: BLE001
                pass
            browser = None


def _do(fn, wait: float = WAIT):
    """Have the worker do one thing, and give its answer. RuntimeError says why not."""
    global _worker
    with _start:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="swim-browser", daemon=True)
            _worker.start()
    box = {"done": threading.Event()}
    _jobs.put((fn, box))
    if not box["done"].wait(wait):
        raise RuntimeError("The server's browser did not answer in time.")
    if "error" in box:
        raise RuntimeError(box["error"])
    return box["got"]


def ask(wid: str, command: dict) -> dict:
    """Do one thing in the workspace's profile of the server's browser. RuntimeError when it cannot."""
    if not ready():
        raise RuntimeError(INSTALL)
    return _do(lambda tab, tabs: tab(wid).act(command))


def forget(wid: str) -> None:
    """A workspace's sign-ins changed from the Mac, or one is no longer shared: its profile is closed as it is, kept
    nowhere, and made again from what is shared at its next use."""
    if _worker is None or not _worker.is_alive():
        return

    def close(tab, tabs):
        if wid in tabs:
            tabs.pop(wid).close(keep=False)
    try:
        _do(close, 20)
    except RuntimeError:
        pass
