"""The quick bar: a conversation with Zero's Main from anywhere, opened with Option+Space (docs/COMMANDK.md).

A quick conversation is a thread of Zero marked `quick`. It is not in the lists of threads: it is the bar's. It keeps
all a thread has (Zero's Main and its powers, voice, approvals, cards), and it ends one of three ways:

- by itself: when the bar closes (`closed`), it waits HOLD for the owner to come back, then is archived in Zero,
  which writes its entry in Zero's history (`sweep`, every EVERY seconds);
- the owner keeps it ("Make it a thread", or said out loud): Zero's Main starts a thread in the project it is about,
  with a brief, or keeps it in Zero (`stay`: it loses `quick` and shows with Zero's threads);
- Zero's Main starts a thread in a project by itself, when there is work to do there.

From the bar, Zero's Main may also add a task or an event in any project (server._compartment asks `may_write`).
"""
from __future__ import annotations

import os
import sys
import threading
from datetime import datetime, timedelta

from . import store

WID = "zero"
HOLD = timedelta(minutes=5)  # how long a closed conversation waits to be opened again
EVERY = 30  # seconds between two looks for conversations to archive
IDLE = timedelta(hours=1)  # an open conversation untouched this long is closed (the bar went without saying so: Swim quit)
KEEP = "Make this a thread."  # the message the owner's click sends

# What Zero's Main reads in a quick conversation (agent.system_prompt).
PROMPT = """
## The quick bar
This conversation is in Swim's quick bar: the owner opened it with Option+Space from anywhere on their computer, as a
small box over what they were doing. It is not in the list of threads. When the bar closes it waits five minutes for
the owner to come back, then is archived in Zero by itself, with its entry in Zero's history.
- Keep replies short: a few lines, no tables, no plan block. One card with buttons at most.
- Work out which project the owner means, from what they say, the projects above and the briefing. When it is clear,
  name it in a word ("In Swim: …"). When it is not, and it matters (an action, a thread, a task), ask one short
  question naming the likely ones ("Swim or Client X?"). Never act on a guess.
- Without asking, you may: answer; add a task to a project's backlog or an event to its calendar (Swim lets you write
  those two in any project from the bar), with the project's id in the address:
  `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json' "$SWIM_URL/api/ws/<project id>/records/task" -d '{{"fields": {{"title": "…", "note": "…"}}}}'` (or `records/event`, with `start`);
  and start a thread in a project when there is real work to do, as above, with `"origin": "{tid}"`, then say where
  with its link. The bar shows that thread as a card under your reply: the owner opens it and talks with that
  project's agent themselves, so do not wait for it or retell it.
- Anything else that acts (sending, paying, merging, a project's files) goes through a thread of that project, or a confirm block.
- When the owner asks to keep this conversation ("make it a thread", "garde ça"), or Swim says they clicked Make it a
  thread: if it is about one project, start a thread there whose text is a full brief of what was said and decided,
  and give its link; if it is about none or several, keep it in Zero, and say it is now with Zero's threads:
  `curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' "$SWIM_URL/api/ws/zero/quick/{tid}/stay"`
"""

ASK_KEEP = ("(From Swim: the owner clicked Make it a thread in the quick bar. Start a thread in the project this is "
            "about, with a full brief, or keep it in Zero, as the quick bar's rules say.)")


def prompt(t: dict | None) -> str:
    return PROMPT.format(tid=t["id"]) if t and t.get("quick") else ""


def _when(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def current(now: datetime | None = None) -> dict | None:
    """The bar's conversation: the one open, or closed less than HOLD ago. None: the bar starts a new one."""
    now = now or datetime.now().astimezone()
    held = [t for t in store.list_threads(WID) if t.get("quick") and not t["archived"]]
    shown = [t for t in held if not t["quick"].get("closed")]
    if shown:
        return max(shown, key=lambda t: t["quick"]["opened"])
    held = [t for t in held if now - _when(t["quick"]["closed"]) < HOLD]
    return max(held, key=lambda t: t["quick"]["closed"]) if held else None


def open_bar(now: datetime | None = None) -> dict | None:
    """The bar opens: its conversation is taken up again when it is still held."""
    t = current(now)
    if t and t["quick"].get("closed"):
        t = store.update_thread(WID, t["id"], quick={**t["quick"], "closed": None})
    return t


def start(text: str, files: list[dict] | None = None) -> dict:
    """A new quick conversation. With no text (the owner starts talking), it holds no message yet."""
    for old in [x for x in store.list_threads(WID) if x.get("quick") and not x["archived"]]:
        close(old["id"], done=True)  # one conversation in the bar at a time
    t = store.create_thread(WID, text or "Quick bar", files=files, empty=not text and not files)
    return store.update_thread(WID, t["id"], quick={"opened": store.now(), "closed": None})


def get(tid: str) -> dict:
    t = store.get_thread(WID, tid)
    if not t.get("quick"):
        raise KeyError(f"{tid} is not in the quick bar")
    return t


def close(tid: str, done: bool = False) -> dict:
    """The bar closed: held HOLD. `done`: the owner started a new one, so it is not taken up again, and goes at the next sweep."""
    t = get(tid)
    if t["quick"].get("closed") and not done:
        return t
    at = datetime.now().astimezone() - (HOLD if done else timedelta(0))
    return store.update_thread(WID, tid, quick={**t["quick"], "closed": at.isoformat(timespec="seconds")})


RECENT = 5  # how many past conversations the bar lists under its box


def recent(most: int = RECENT) -> list[dict]:
    """The bar's last conversations, newest first, the one it holds now left out: those archived by themselves (taken
    up again in the bar, `resume`) and those kept (now Zero's threads, opened in the main window)."""
    held = current()
    out = [t for t in store.thread_heads(WID)
           if (t.get("quick") or t.get("kept")) and t.get("count") and not (held and t["id"] == held["id"])]
    out.sort(key=lambda t: t["updated"], reverse=True)
    return [{"id": t["id"], "title": t["title"], "updated": t["updated"], "kept": not t.get("quick"),
             "archived": bool(t["archived"])} for t in out[:most]]


def resume(tid: str) -> dict:
    """A past conversation of the bar taken up again in it: the one held now is put away, this one is open again."""
    t = get(tid)
    for old in [x for x in store.list_threads(WID) if x.get("quick") and not x["archived"] and x["id"] != tid]:
        close(old["id"], done=True)  # one conversation in the bar at a time
    return store.update_thread(WID, tid, archived=False, quick={**t["quick"], "opened": store.now(), "closed": None})


def stay(tid: str) -> dict:
    """Kept: the conversation becomes a thread of Zero, in its list."""
    get(tid)
    t = store.update_thread(WID, tid, quick=None, kept=store.now())
    store.commit(WID, f"Kept from the quick bar: {t['title']}")
    return t


def archive(tid: str) -> dict:
    """Archived as the owner archives a thread: its entry in Zero's history, its worktree given back."""
    from . import habits, history, tidy
    t = store.update_thread(WID, tid, archived=True)
    store.commit(WID, f"Archive the quick bar: {t['title']}")
    if t["messages"]:
        history.start(WID, tid)
    habits.happened(WID, "thread.archived", t["title"], tid)
    threading.Thread(target=tidy.release, args=(WID, tid), daemon=True).start()
    return t


def sweep(now: datetime | None = None) -> list[str]:
    """Archive the conversations closed more than HOLD ago, once their agent has finished. Returns their ids."""
    from . import agent
    now, done = now or datetime.now().astimezone(), []
    for t in store.list_threads(WID):
        q = t.get("quick")
        if q and not q.get("closed") and not t["archived"] and now - datetime.fromisoformat(t["updated"]) >= IDLE:
            q = close(t["id"])["quick"]
        closed = _when(q.get("closed")) if q else None
        if not closed or t["archived"] or now - closed < HOLD or agent.running(t):
            continue
        try:
            archive(t["id"])
            done.append(t["id"])
        except Exception as exc:  # tried again at the next look
            print(f"The quick bar's {t['id']} was not archived: {exc}", file=sys.stderr)
    return done


def may_write(tid: str, method: str, parts: list[str]) -> bool:
    """Zero's Main, in a quick conversation, adds a task or an event in another project."""
    if method != "POST" or parts[3:4] != ["records"] or parts[4:] not in (["task"], ["event"]):
        return False
    try:
        return bool(store.get_thread(WID, tid).get("quick"))
    except KeyError:
        return False


def routine(every: int = EVERY) -> threading.Event:
    stop = threading.Event()
    if "PYTEST_CURRENT_TEST" in os.environ:
        return stop

    def run() -> None:
        while not stop.wait(every):
            try:
                sweep()
            except Exception as exc:
                print(f"The quick bar was not swept: {exc}", file=sys.stderr)

    threading.Thread(target=run, daemon=True, name="quick").start()
    return stop


# ------------------------------------------------------------------ go to
# What the bar lists as the owner types, before they ask Zero anything: no model, from the files Swim keeps.

FIND_MOST = 12
FIND: list = []  # more to find, each (words) -> [(score, item)] of one kind, its name first: ("call", <a function>)
KINDS = ("workspace", "thread", "call", "person", "task", "file")  # the order they come in, at the same score


def _score(words: list[str], label: str, more: str = "") -> float:
    """How well the words match: 0 unless each is in the label (or in what is said beside it). A word that starts the
    label, or one of its words, counts more."""
    low, extra = label.lower(), more.lower()
    if not all(w in low or w in extra for w in words):
        return 0
    s = 1.0
    for w in words:
        if low.startswith(w):
            s += 3
        elif f" {w}" in f" {low}":
            s += 2
        elif w in low:
            s += 1
    return s


def find(q: str, most: int = FIND_MOST) -> list[dict]:
    """Workspaces, threads, people, tasks and knowledge files whose name holds every word typed, best first. Each
    with `go`, the address of the main window's page that opens it."""
    from . import people, records
    words = q.lower().split()
    if not words:
        return []
    found: list[tuple[float, int, str, dict]] = []

    def add(kind: str, score: float, item: dict) -> None:
        if score:
            found.append((score, KINDS.index(kind), item.get("when") or "", {"kind": kind, **item}))

    for ws in store.workspaces():
        wid, where = ws["id"], f"{ws['num']} {ws['name']}"
        add("workspace", _score(words, ws["name"], ws["num"]) * 1.5, {"label": ws["name"], "sub": ws["num"], "go": f"#/w/{wid}"})
        for t in store.thread_heads(wid):  # their heads, kept between calls: a whole conversation is never needed here
            if t.get("quick") or t.get("hidden"):  # a quick conversation, an agent call: in no list
                continue
            s = _score(words, t["title"], where) * (0.6 if t["archived"] else 1)
            add("thread", s, {"label": t["title"], "sub": where + (" · archived" if t["archived"] else ""),
                              "go": f"#/w/{wid}/t/{t['id']}", "when": t["updated"]})
        try:
            tasks = [r for r in records.find(wid, "task") if not r["fields"].get("plan")]
        except Exception:  # a workspace whose records cannot be read still lists the rest
            tasks = []
        for r in tasks:
            f = r["fields"]
            s = _score(words, f["title"], where) * (0.6 if f.get("status") == "done" else 1)
            add("task", s, {"label": f["title"], "sub": where + (" · done" if f.get("status") == "done" else ""),
                            "go": f"#/w/{wid}/tasks/{r['id']}"})
        for name in _knowledge(wid) if store.part_on(wid, "knowledge") else []:
            add("file", _score(words, name, where), {"label": name, "sub": where,
                                                     "go": f"#/w/{wid}/knowledge/{_enc(name)}"})
    for kind, more in FIND:
        for score, item in more(words):
            add(kind, score, item)
    for p in people.everyone():
        sub = " · ".join(x for x in (p.get("role"), p.get("company")) if x)
        add("person", _score(words, p.get("name") or "", f"{sub} {' '.join(p.get('emails') or [])}"),
            {"label": p.get("name") or "", "sub": sub, "go": f"#/w/zero/people/{p['id']}"})
    found.sort(key=lambda f: (-f[0], f[1], _neg(f[2])))
    return [f[3] for f in found[:most]]


def _knowledge(wid: str) -> list[str]:
    """The knowledge files' names, as store.list_knowledge names them, without opening each one for its summary."""
    kb = store.state_dir(wid) / "knowledge"
    out = []
    for p in sorted(kb.rglob("*")):
        rel = p.relative_to(kb)
        if not any(part.startswith(".") for part in rel.parts) and p.is_file():
            out.append(rel.as_posix())
    return out


def _enc(name: str) -> str:
    from urllib.parse import quote
    return quote(name, safe="")


def _neg(when: str) -> str:
    """A date sorted newest first."""
    return "".join(chr(0x10FFFF - ord(c)) for c in when) if when else "\U0010ffff"
