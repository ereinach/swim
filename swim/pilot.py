"""The pilot: an agent acts in its workspace's browser: the pane of the desktop app (desktop/pilot.js) while the
window is open, else the server's own browser (headless.py), signed in to the sites the owner shared (signins.py).

For a service with no API that the owner signed in to there (a tax office's portal, a bank). The agent asks one
thing at a time (`POST /api/ws/<id>/browser`): open an address, read the page, click, fill a field, pick an
option. Each answer is the page as it then stands: its text, and its links, buttons and fields, each with a `ref`
to name it by. The desktop app asks for what to do (`next`), does it in that workspace's own profile, and hands
the answer back (`done`).

Three rules, kept here and in the desktop app, whatever the agent was told:
- A click that looks final (Submit, Pay, Send, Delete…, a submit button that does not only move the form on: page.js
  STEP; and Enter outside a search field) is always put to the owner, as an approval in the thread that says what is
  clicked and where. Refused, it is not done. Filling the form, Next, Continue and Search are the agent's to do.
- The pilot never types in a password field: the owner signs in themselves.
- It works in its own workspace's profile only, as every route of a workspace. A workspace that ticks synced browser
  profiles (cookiesync.py) shows one of them at a time; `profile` on a command shows another first (desktop/profiles.js),
  and every answer says which (`profile`). The server's own browser has none: there it is not said.

In the desktop app each thread has its own pane (desktop/panes.js), all on the workspace's profile: an agent acts in
its own thread's, so two threads never take turns there (`per=thread` on the window's `next` says it has them, `_per`).
A browser that is one per workspace (the server's own, or a window from before the panes) is used one thread at a time:
a multi-page form cannot be shared. A thread's first call holds the browser it acts in (`_held`, by `_which`) until its
turn ends (`release`, from agent._finish) or it stays idle `HOLD` seconds; another thread's call for the same browser
waits up to `QUEUE` seconds for it, then is refused with the thread that holds it (Busy). The owner is never held.
The page knows it too (`held` and `browsing`, in /api/state, announced by the pulse when they change): while a thread's
agent holds a pane, the projector navigates it only by the owner's own hands, never by itself (a thread's tab restored,
a site a reply projected, the echo of the pilot's own `open`: web/projector.js, `auto`), and says so in its bar.

Nothing is kept: a command lives in memory until it is answered. Standard library only (the server's browser
imports Playwright by itself, when it is there).
"""
from __future__ import annotations

import collections
import re
import secrets
import threading
import time

from . import devproxy, headless, permissions, pulse

DOES = ("open", "read", "click", "fill", "select", "check", "press", "back", "shot", "console",
        "view", "tap", "type", "scroll")
OWNER_ONLY = ("view", "tap", "type", "scroll")  # the phone's hands on the browser: an agent has refs, not fingers
SEEN = 30  # what the activity log keeps per workspace
WAIT = 45  # seconds the desktop app has to do one thing
ASLEEP = 60  # seconds without the desktop app asking: it is not open
HOLD = 180  # seconds a thread keeps the browser after its last call, unless its turn ends first
QUEUE = 60  # seconds another thread's call waits for it
RISK = "It may send, pay or delete something for good."

_lock = threading.Condition()
_queue: list[dict] = []
_answers: dict[str, dict] = {}
_seen = 0.0  # when the desktop app last asked
_log: dict[str, collections.deque] = {}  # per workspace, what was asked of its browser lately (the phone shows it)
_held: dict[str, dict] = {}  # per browser (`_which`), the thread using it: {tid, at (its last call), busy (calls running)}
_per = False  # the desktop app has a pane per thread (it said so on its last `next`)
_far = ""  # the address the desktop app reaches Swim by, when it is on another machine: a local address goes through it


class Away(RuntimeError):
    """The desktop app is not there to do it."""


class Busy(RuntimeError):
    """Another thread of the workspace is using its browser."""


def _free(h: dict | None, tid: str) -> bool:
    return not h or h["tid"] == tid or (not h["busy"] and time.time() - h["at"] > HOLD)


def _which(wid: str, tid: str) -> str:
    """The browser a thread's call acts in: its own pane in a desktop app that has one per thread (`<wid>/<tid>`), else
    the workspace's one browser (`<wid>`: the server's own, or an older window's)."""
    with _lock:
        mine = _per and time.time() - _seen <= ASLEEP
    return f"{wid}/{tid}" if mine and tid else wid


def _take(wid: str, tid: str, wait: float | None = None) -> str:
    """Hold the browser thread `tid` acts in, waiting a while for the thread using it. Returns which. Raises Busy."""
    end = time.time() + (QUEUE if wait is None else wait)
    key = _which(wid, tid)
    with _lock:
        while not _free(_held.get(key), tid):
            left = end - time.time()
            if left <= 0:
                other = _held[key]["tid"]
                try:
                    from . import store
                    title = store.get_thread(wid, other).get("title") or other
                except Exception:
                    title = other
                raise Busy(f'The browser is in use by another thread of this workspace, "{title}" ({other}), in the middle '
                           "of its own pages. It is free once that thread's turn ends. Do not work around it: tell the owner "
                           "and stop, or try again later.")
            _lock.wait(min(left, 5))
        h = _held.get(key)
        new = not h or h["tid"] != tid or (not h["busy"] and time.time() - h["at"] > HOLD)
        if not h or h["tid"] != tid:
            h = _held[key] = {"tid": tid, "at": time.time(), "busy": 0}
        h["busy"] += 1
    if new:
        pulse.changed(wid)  # the page: the browser is a thread's now (held, browsing)
    return key


def _leave(key: str, tid: str) -> None:
    with _lock:
        h = _held.get(key)
        if h and h["tid"] == tid:
            h["busy"], h["at"] = max(0, h["busy"] - 1), time.time()
        _lock.notify_all()


def release(wid: str, tid: str) -> None:
    """The thread's turn is over: what it held (its own pane, the workspace's browser) is free."""
    freed = False
    with _lock:
        for key in (wid, f"{wid}/{tid}"):
            h = _held.get(key)
            if h and h["tid"] == tid and not h["busy"]:
                _held.pop(key)
                freed = True
        _lock.notify_all()
    if freed:
        pulse.changed(wid)


def browsing(wid: str) -> list[str]:
    """For the page: the threads whose agent is at work in its own pane now. The projector leaves each of those be."""
    with _lock:
        return sorted(h["tid"] for key, h in _held.items() if key == f"{wid}/{h['tid']}" and not _free(h, ""))


def holding(wid: str) -> str:
    """The thread holding the workspace's browser, or ""."""
    with _lock:
        h = _held.get(wid)
        return "" if _free(h, "") else h["tid"]


def held(wid: str) -> dict | None:
    """For the page: the thread holding the workspace's one browser ({tid, title}), or None. While there is one, the
    projector does not navigate the pane by itself. With a pane per thread, see `browsing`."""
    tid = holding(wid)
    if not tid:
        return None
    try:
        from . import store
        title = store.get_thread(wid, tid).get("title") or tid
    except Exception:
        title = tid
    return {"tid": tid, "title": title}


def next(wait: float = 20, far: str = "", per: bool = False) -> dict | None:
    """The desktop app asks what to do: the oldest command, or None after `wait` seconds with none.
    `far`: the address it reaches Swim by, when it is on another machine. `per`: it has a pane per thread."""
    global _seen, _far, _per
    _far, _per = far, per
    end = time.time() + wait
    with _lock:
        while True:
            _seen = time.time()
            if _queue:
                return _queue.pop(0)
            left = end - time.time()
            if left <= 0:
                return None
            _lock.wait(min(left, 5))


def done(cid: str, result: dict) -> None:
    with _lock:
        _answers[cid] = result
        _lock.notify_all()


def ask(wid: str, command: dict, wait: float = WAIT, tid: str = "") -> dict:
    """Have one thing done in the workspace's browser, and give its answer: by the desktop app when the window is open
    (in the pane of thread `tid`; with none, the one the workspace showed last), else by the server's own browser
    (headless.py) when this Swim has one. Raises Away."""
    cid = secrets.token_hex(6)
    with _lock:
        away = time.time() - _seen > ASLEEP
    if away:
        if not headless.ready():
            raise Away("The desktop app is not open: the browser lives there (`swim app`), and this Swim has no browser of its own (private/docs/HOSTING.md).")
        try:
            return headless.ask(wid, command)
        except RuntimeError as why:
            raise Away(str(why)) from None
    with _lock:
        _queue.append({**command, "id": cid, "wid": wid, "tid": tid})
        _lock.notify_all()
        end = time.time() + wait
        while cid not in _answers:
            left = end - time.time()
            if left <= 0:
                if any(c["id"] == cid for c in _queue):
                    _queue[:] = [c for c in _queue if c["id"] != cid]
                raise Away("The browser did not answer in time.")
            _lock.wait(left)
        return _answers.pop(cid)


# A final step that spends money, in English and French: still asked in a turn sent with `!!go`.
MONEY = re.compile(r"\b(pay|payer|paiement|buy|acheter|purchase|order|commander|checkout|transfer|virer|virement|donate|"
                   r"donner|subscribe|abonner|s'abonner|place\s+order|passer\s+commande|remit|remettre)\b", re.I)


def _approved(wid: str, tid: str, what: str, patience: float = 600) -> str:
    """Put a final-looking step to the owner, in the thread. Returns "" once they allow it, or why not.
    With `!!go`, only one that spends money is asked."""
    return permissions.owner_says(wid, tid, "Browser", what, RISK, patience, critical=bool(MONEY.search(what.split("\n")[0])))


def _note(wid: str, who: str, command: dict, got: dict) -> None:
    """Keep one line of what was done in the browser, for whoever watches it. Nothing typed is kept."""
    if command.get("do") in ("view", "console", "read", "shot"):
        return
    what = command.get("url") or (f"ref {command['ref']}" if "ref" in command else "") or command.get("key") or ""
    line = {"at": time.time(), "who": who, "do": command["do"], "what": str(what)[:120],
            "url": str(got.get("url", ""))[:200], "error": str(got.get("error", ""))[:120]}
    with _lock:
        _log.setdefault(wid, collections.deque(maxlen=SEEN)).append(line)


def activity(wid: str) -> list[dict]:
    with _lock:
        return list(_log.get(wid, ()))


def act(wid: str, command: dict, tid: str = "") -> dict:
    """One thing an agent (`tid`, its thread) or the owner asks of the browser. A final-looking step comes back
    from the desktop app not done (`final`): the owner is asked, then it is done for good."""
    if command.get("do") not in DOES:
        raise ValueError(f"do: one of {', '.join(DOES)}")
    command = {k: v for k, v in command.items() if k != "sure"}
    with _lock:
        far, away = _far, time.time() - _seen > ASLEEP
    if command["do"] == "open" and far and not away:  # a server run here, shown on another machine: through the dev proxy
        command["url"] = devproxy.through(str(command.get("url") or ""), far)
    if not tid:
        return _act(wid, command, tid)
    key = _take(wid, tid)
    try:
        return _act(wid, command, tid)
    finally:
        _leave(key, tid)


def _act(wid: str, command: dict, tid: str) -> dict:
    got = ask(wid, command, tid=tid)
    if got.get("final") and tid:
        held = got["final"] + (f", held because {got['why']}" if got.get("why") else "")
        why = _approved(wid, tid, f"{held}\non {got.get('url', '')}")
        if why:
            return {"error": why, "refused": True, "held": held}
    if got.get("final"):
        got = ask(wid, {**command, "sure": True}, tid=tid)
    _note(wid, "agent" if tid else "you", command, got)
    return got


CONSOLE = """- `{"do": "console"}` gives what the page wrote in its console since it loaded (`logs`: level, message, source; the last 50, `"most"` for more, `"serious": true` for its warnings and errors only).
"""


def _profiles(wid: str) -> str:
    """The line on the synced browser profiles this workspace's browser may show, or none."""
    from . import cookiesync, store
    try:
        ticked = store.inherited(store.workspace(wid)).get("browsers") or []
    except Exception:  # noqa: BLE001 — a workspace gone: nothing to say
        return ""
    there = [p for p in cookiesync.profiles() if p["id"] in ticked]
    if not there:
        return ""
    names = "; ".join(f'`{p["id"]}` ({p.get("name") or p["profile"]}{", " + p["account"] if p.get("account") else ""})' for p in there)
    return (f'- This browser shows one profile at a time, each signed in as its own: `swim` (the sign-ins made in Swim), {names}. '
            'Each answer says which (`profile`). To act as another account, add `"profile": "<id>"` to a command (the owner sees it switch too); '
            'pick the one whose account the work is for, and say which you used.\n')


def prompt(wid: str) -> str:
    """What an agent is told about the browser, in a workspace with the Administration panel."""
    return f"""
## The browser
You can act in this workspace's browser, the one the owner sees in the projector of the desktop app beside this thread, signed in as they left it. When their desktop app is closed, the same calls act in the server's own browser instead (the answer then says `"where": "server"`), signed in only to the sites the owner shared with it. Use it for a service with no API and no connection among your apps (a tax office's portal, a bank). A public page is read with WebFetch and found with WebSearch, never here: this browser holds the owner's sign-ins.
- One thing at a time: `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json' "$SWIM_URL/api/ws/{wid}/browser" -d '{{"do": "open", "url": "https://…"}}'`. Also `{{"do": "read"}}`, `{{"do": "click", "ref": 12}}`, `{{"do": "fill", "ref": 7, "text": "1250.00"}}`, `{{"do": "select", "ref": 9, "value": "<an option>"}}`, `{{"do": "check", "ref": 4, "on": true}}`, `{{"do": "press", "key": "Tab"}}`, `{{"do": "back"}}`, `{{"do": "shot"}}` (a picture of the page, saved to the path it gives: read it when the text is not enough).
- Each answer is the page as it then stands: `url`, `title`, `text`, and `parts`, its links, buttons and fields, each with the `ref` to name it by, and `errors`, what its console reported as errors since it loaded, when any. Refs change with the page: use the ones of the last answer.
{CONSOLE}{_profiles(wid)}- The owner signs in themselves: when a page asks for a password or a code, say so and wait for them. You cannot type in a password field. In the server's browser (`signin` in the answer), stop there: the owner signs in again on their computer, or shares the site with the lock in the browser's bar when they never did.
- Fill forms and move them on (Next, Continue, Search) without asking. A click that looks final (Submit, Pay, Send, Delete, Enter outside a search field) waits for the owner's answer in this thread; your call holds until then, and a refusal says which click was held and why (`held`). A button outside any form (Show more, Show transcript, a tab) is clicked at once. Before it, show them exactly what will be sent (a confirm block with each figure). Refused, do not get it done another way.
- In the desktop app your thread has its own page, the first tab of its projector: no other thread changes it, and it stays as you left it between turns. The sign-ins are the workspace's, shared by all its threads. The server's own browser is one for the workspace, one thread at a time: when another thread is using it, your call waits up to a minute, then answers 409 with which thread holds it: tell the owner and stop, never work around it.
- After every fill, read the value back from the answer. On a page that does not look as expected, stop and say what you see rather than guess.
"""


def dev_prompt(wid: str) -> str:
    """What the other workspaces' agents are told: the browser, to check a page they work on (its text, its console)."""
    return f"""
## The browser
The projector's browser in the desktop app is this workspace's, with a page of its own for this thread. To check a page you build or run (a local server, a deploy), open and read it there, then read its console: `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json' "$SWIM_URL/api/ws/{wid}/browser" -d '{{"do": "open", "url": "http://localhost:5173"}}'`. A server you run here is reached at its own `http://localhost:<port>`: when the owner's window is on another machine, Swim carries the address to it by itself (`/dev/<port>/`), so never change it. Also `{{"do": "read"}}`, `{{"do": "shot"}}` (a picture of the page, saved to the path it gives) and:
{CONSOLE}- In the desktop app your thread has its own page, the first tab of its projector: no other thread changes it, and it stays as you left it between turns. The sign-ins are the workspace's, shared by all its threads. The server's own browser is one for the workspace, one thread at a time: when another thread is using it, your call waits up to a minute, then answers 409 with which thread holds it: tell the owner and stop, never work around it.
- Each page comes back with `errors`, what its console reported as errors since it loaded, when any: look at them before saying a page works. A 503 answer means the desktop app is not open and the server has no browser of its own: say so, and check another way.
"""
