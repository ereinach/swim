"""Noctambulist: each night, a workspace tidies what it knows, as an agent's memory does while it sleeps (a "dream").

A noctambulist walks about at night while others sleep: it does the workspace's tidying while the owner does.

Each night at HOUR (after Tidy), or as soon as the computer is awake after it, each workspace gets one pass:

1. Threads (Python, no model): a thread that is resolved (its agent, or Tidy, suggested archiving it: `suggest_archive`)
   and untouched for AFTER days is archived, as the owner's Archive button does (`tidy.archived`), unless something
   waits on the owner there, its agent works, its branch holds work not merged, or the owner said Keep (`keep` on the
   thread: the count of its messages then; a new message lifts it). One whose work is not merged is left, and told
   once in the night's message. The lists show how many days a thread has left (`archives_in`), with Keep.
2. Then, when something came in, one turn of the workspace's Main in its "Noctambulist" thread (one per workspace, each night
   a new message in it, so the owner reads there what changed):
   - the index: the messages said in threads since the last pass (in Zero, recorded calls among them), the files dropped
     in the knowledge base or in chats, and the pointers and records' refs that lead nowhere (links.py). The agent points
     to them from the index pages, People's interactions and the records they gave rise to (`refs`), and fixes or removes
     the broken ones; it copies nothing (sources.py);
   - the backlog, where the workspace shows it (`tasks` in its panels): tasks whose work shipped marked done,
     duplicates merged, tasks put under their goals, blockers set, notes brought up to date. It never deletes a task,
     and lists each change in its reply;
   - People, where the workspace reaches them: the people the new sources are about, their interactions logged, the
     ones missing proposed; in Zero, which keeps People, the pairs that may be one person (`people.duplicates`), told once.
   - friction (friction.py): where the agents' work rubbed in the last days (tools the owner refused, checks that failed,
     turns that stalled or ended on an error, the owner's corrections), every thread's side by side. The agent looks
     for what repeats across threads, which no thread's own agent can see, and proposes where the lesson goes (a
     principle, a line of a specialist's cheatsheet or of a skill), each with its count and its passages, as actions
     the owner applies with a click.
   A night with nothing new costs nothing.

A workspace's first pass also converts what was written before pointers: each note that repeats a source becomes a
pointer to it when the source can be found, and one whose source cannot be found stays, marked "(no source)". In
Zero, that is People's notes and interactions, which are kept once for every workspace.

    .swim/runs/noctambulist.json   when the last pass ran, the Noctambulist thread, whether the first pass was sent, what was told

Out of git. Off under pytest, where `check` is called by hand. Was the nightly index, then Noctambulist
(`runs/indexing.json`, `runs/noctiluca.json`, the "Index" and "Noctiluca" threads): their state and thread carry over.
"""
from __future__ import annotations

import math
import os
import sys
import threading
from datetime import datetime, timedelta

from . import agent, friction, links, people, permissions, sources, store, tidy

HOUR = 5  # after Tidy, at 4:00
AFTER = 7  # days a resolved thread rests before it is archived
MOST = 40  # threads listed in one night, the most recent first
TITLE = "Noctambulist"


def _path(wid: str):
    return store.state_dir(wid) / "runs" / "noctambulist.json"


def _state(wid: str) -> dict:
    runs = store.state_dir(wid) / "runs"  # its names before: Noctiluca, the nightly index
    return store.read_json(_path(wid)) or store.read_json(runs / "noctiluca.json") or store.read_json(runs / "indexing.json") or {}


def due(last: str, now: datetime) -> bool:
    """Whether it has not run since the last HOUR o'clock."""
    mark = now.replace(hour=HOUR, minute=0, second=0, microsecond=0)
    if now < mark:
        mark -= timedelta(days=1)
    return not last or datetime.fromisoformat(last) < mark


def _stamp(path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- threads

def resolved(t: dict) -> bool:
    """Whether a thread is one Noctambulist archives once it has rested AFTER days: its goal said met, nothing waiting there,
    and the owner did not say Keep since its last message. A head (store.thread_heads) does as well as a whole thread."""
    said = t.get("count", len(t.get("messages") or []))
    return bool(t.get("suggest_archive") and not t.get("archived") and not t.get("quick") and not t.get("hidden") and not agent.running(t)
                and not t.get("needs_you") and not t.get("later") and not permissions.pending(t) and t.get("keep") != said)


def archives_in(t: dict, unmerged: set | None = None, now: datetime | None = None) -> int | None:
    """In how many days Noctambulist archives the thread (0: at its next pass), or None when it does not."""
    if not resolved(t) or t["id"] in (unmerged or ()):
        return None
    rested = ((now or datetime.now().astimezone()) - datetime.fromisoformat(t["updated"])).total_seconds() / 86400
    return max(0, math.ceil(AFTER - rested))


def keep(wid: str, tid: str) -> dict:
    """The owner's Keep: Noctambulist leaves the thread until something is said in it again."""
    with store.lock:
        t = store.get_thread(wid, tid)
        t["keep"] = len(t["messages"])
        store.save_thread(t)
    return t


def archive(wid: str, now: datetime, skip: str = "") -> tuple[list[dict], list[dict]]:
    """Archive the resolved threads that rested AFTER days. Returns those archived, and those left because their work
    is not merged."""
    every = [t for t in store.thread_heads(wid) if t["id"] != skip]
    ripe = [t for t in every if resolved(t) and archives_in(t, None, now) == 0]
    waiting = store.unmerged(wid, ripe) if ripe else set()
    done, left = [], []
    for t in ripe:
        if t["id"] in waiting:
            left.append(t)
            continue
        with store.lock:
            whole = store.get_thread(wid, t["id"])
            if not resolved(whole) or whole["updated"] != t["updated"]:
                continue  # it moved meanwhile
            whole["archived"] = True
            store.save_thread(whole)
        tidy.archived(wid, t["id"])
        done.append(t)
    if done:
        store.commit(wid, f"Noctambulist: {len(done)} resolved thread{'s' * (len(done) != 1)} archived")
    return done, left


# ---------------------------------------------------------------- what came in

def came_in(wid: str, since: str, skip: str = "") -> dict:
    """What came in since `since` (an ISO time, "" for always): threads with the span of their new messages,
    knowledge files and uploads."""
    threads = []
    for t in store.list_threads(wid):  # newest first
        if t["id"] == skip or agent.running(t):
            continue
        new = [m["id"] for m in t["messages"] if not since or m["time"] > since]
        if new:
            call = bool(t["messages"] and t["messages"][0].get("call"))
            r = sources.ref("call", t["id"]) if call and wid == "zero" else sources.ref("thread", wid, t["id"], part=f"{new[0]}-{new[-1]}")
            threads.append({"title": t["title"], "ref": r, "call": call, "archived": t.get("archived", False)})
    kb = store.state_dir(wid) / "knowledge"
    docs = [k["name"] for k in store.list_knowledge(wid)
            if not k["name"].startswith("index/") and (not since or _stamp(kb / k["name"]) > since)]
    up = store.state_dir(wid) / "uploads"
    uploads = sorted(p.name for p in up.iterdir() if p.is_dir() and (not since or _stamp(p) > since)) if up.is_dir() else []
    return {"threads": threads[:MOST], "more": max(0, len(threads) - MOST), "docs": docs, "uploads": uploads}


def backlog_on(wid: str) -> bool:
    return "tasks" in (store.workspace(wid).get("panels") or [])


def _pair(d: dict) -> str:
    return f"{d['a']['id']}|{d['b']['id']}"


def brief(wid: str, new: dict, broken: list, first: bool, day: str, archived: list | None = None,
          unmerged: list | None = None, backlog: bool = False, dups: list | None = None, index: bool = True,
          rubs: dict | None = None) -> str:
    """The night's message to the workspace's Main. `index` False: its Knowledge is switched off, no Index section.
    `rubs`: the friction gathered (friction.gather), when there is some to learn from."""
    lines = [f"Noctambulist: the night of {day}", "",
             "Swim's nightly pass, where you tidy what this workspace knows. Leave this thread's own messages out."]
    if archived or unmerged:
        lines += ["", f"## Threads (resolved, untouched for {AFTER} days)"]
        lines += [f"- Archived tonight: {t['title']}: `{sources.ref('thread', wid, t['id'])}`" for t in archived or []]
        lines += [f"- Left, its work is not merged: {t['title']}: `{sources.ref('thread', wid, t['id'])}`" for t in unmerged or []]
        lines.append("Say them in your reply. Name the ones left, so the owner merges or archives them.")
    if index:
        lines += ["", "## Index",
                  "Point to what came in since the last pass, from the index pages (`knowledge/index/<subject>.md`) "
                  "and, for people, from their interactions in People, as your instructions say: subjects and pointers, never what a source says. "
                  "Read each source with the source route before you index it. Skip what holds nothing worth finding again (a greeting, a test, "
                  "a thread about Swim's own work that its history already tells).",
                  "When a new source gave rise to a task, an event or an invoice (or is about one), give that record a ref to the passage "
                  "(`refs`, rel `source`, or `about`, `mentions`), so the lookup leads from one to the other (docs/LINKS.md)."]
        if new["threads"]:
            lines += ["", "### Threads and calls (the new messages)"]
            lines += [f"- {t['title']}{' (a recorded call)' if t['call'] else ''}{' (archived)' if t['archived'] else ''}: `{t['ref']}`"
                      for t in new["threads"]]
            if new["more"]:
                lines.append(f"- and {new['more']} more, older: list them with `GET $SWIM_URL/api/ws/{wid}/threads`")
        if new["docs"] or new["uploads"]:
            lines += ["", "### Documents"]
            lines += [f"- `{sources.ref('doc', wid, d)}`" for d in new["docs"]]
            lines += [f"- `{sources.ref('doc', wid, 'uploads/' + u)}`" for u in new["uploads"]]
        if broken:
            lines += ["", "### Pointers and refs that lead nowhere (fix each one, or take it out)"]
            lines += [f"- {page}: `{r}`: {why}" for page, r, why in broken]
        if not (new["threads"] or new["docs"] or new["uploads"] or broken):
            lines.append("Nothing new to index tonight.")
        if first:
            mine = (" Here in Zero, do the same for People: each person's notes and each interaction whose summary says what was said "
                    "rather than what it was about. Find the source (a call, a thread, a mail), give the interaction its `cite` and a summary of "
                    "subjects; a note the owner wrote stays theirs.") if wid == "zero" else ""
            lines += ["", "### Once: what was written before pointers",
                      "Read the knowledge base. Each passage that repeats what a source said (a call, a thread, a mail) becomes a pointer to it on "
                      "the index page of its subject, and leaves the page it was in. When its source cannot be found, it stays where it is, marked "
                      "\"(no source)\". Documents stay as they are: the vision and strategy, `project.md`, research with its links." + mine]
    if backlog:
        lines += ["", "## Backlog",
                  "Read the backlog (the tasks without `plan`) and this workspace's recent history, then bring it up to date yourself:",
                  "- a task whose work shipped (a thread that worked on it merged or archived, its history entry says it is done): status done;",
                  "- a task a thread is working on: its `thread` and status `run`; one whose thread is archived and not done: back to todo, its note saying where it stopped;",
                  "- two tasks that are one: keep the clearer, bring the other's note into it, mark the other done with a note \"Merged into <id>\";",
                  "- tasks that go together under a goal or a group (`parent`), and what each one waits on (`blocked_by`);",
                  "- a note that no longer says what done looks like, or misses the threads and sources it came from: brought up to date.",
                  "Never delete a task, never change what the owner owns (`owner: you`) beyond its parent and blockers, and leave alone what is fine. "
                  "List each change in your reply, one line each, with the task's title."]
    if store.people_on(wid):
        lines += ["", "## People",
                  "For each new source above that is about someone outside the owner: check they are in People and the interaction is logged, "
                  "pointing to the passage. Someone who matters and is not in People: a person card in your reply."]
        if dups:
            lines += ["These may be one person (the owner merges them in People; say each pair in your reply, with why you think so or not):"]
            lines += [f"- {d['a']['name']} (`{d['a']['id']}`) and {d['b']['name']} (`{d['b']['id']}`): {d['why']}" for d in dups]
    if rubs:
        lines += friction.brief(wid, rubs, principles=store.part_on(wid, "principles"), specialists=store.part_on(wid, "agents"))
    lines += ["", "Reply in a few lines, by section: what you archived, indexed, changed in the backlog and in People, what you fixed, "
              "and what you could not. What the owner should look at (a task that looks done, two that are one, a task you may "
              "not change because it is theirs, one whose thread is archived) never comes as prose asking them to go and do it: "
              "end with an actions block, one action per item with the default you propose as its button (`do:`), which they "
              "apply, discuss or skip with a click, from the phone too. A task that looks done: `- change: <its title>` with "
              "`id:`, `status: done`, `do: Mark done`. Two tasks that are one: `- change:` the one to close, with `id:`, "
              "`into: <the id kept>`, `do: Close duplicate`. One to take up again: `status: todo`, `do: Back to todo`."]
    return "\n".join(lines)


def check(wid: str, port: int, now: datetime | None = None) -> str | None:
    """The night's pass for one workspace: its resolved threads archived, then its Main's turn when something came in.
    Returns the Noctambulist thread, or None."""
    now = now or datetime.now().astimezone()
    st = _state(wid)
    tid = st.get("thread", "")
    try:
        t = store.get_thread(wid, tid) if tid else None
    except KeyError:
        t = None
    if t and agent.running(t):
        return None  # last night's pass is still going: tried again at the next look
    archived, left = archive(wid, now, skip=tid)
    told = set(st.get("told") or [])
    unmerged = [x for x in left if x["id"] not in told]
    dups = [d for d in people.duplicates() if _pair(d) not in set(st.get("pairs") or [])] if wid == "zero" else []
    stamp = now.isoformat(timespec="seconds")
    if store.part_on(wid, "knowledge"):
        new, broken, first = came_in(wid, st.get("last", ""), skip=tid), sources.broken(wid) + links.broken(wid), not st.get("converted")
    else:  # Knowledge switched off: nothing is indexed, and what comes in meanwhile waits for it to be on again
        new, broken, first = {"threads": [], "more": 0, "docs": [], "uploads": []}, [], False
        stamp = st.get("last", "")
    rubs = friction.gather(wid, st.get("friction", ""), now, skip=tid)
    seen = now.isoformat(timespec="seconds")  # friction has its own mark: `last` stands still while Knowledge is off
    keep_told = {"friction": seen, "told": sorted(told & {x["id"] for x in left} | {x["id"] for x in unmerged}),
                 "pairs": sorted(set(st.get("pairs") or []) | {_pair(d) for d in dups})}
    if not (new["threads"] or new["docs"] or new["uploads"] or broken or first or archived or unmerged or dups or rubs):
        store.write_json(_path(wid), {**st, "last": stamp, **keep_told})
        return None
    text = brief(wid, new, broken, first, now.date().isoformat(), archived, unmerged, backlog_on(wid), dups,
                 index=store.part_on(wid, "knowledge"), rubs=rubs)
    if t:
        store.add_message(wid, tid, "Swim", "user", text, pending=True)
        if t["title"] in ("Index", "Dream", "Noctiluca"):  # its names before
            store.update_thread(wid, tid, title=TITLE)
    else:
        tid = store.create_thread(wid, text, who="Swim")["id"]
        store.update_thread(wid, tid, title=TITLE)  # its own title, kept: titles.py leaves it
    store.write_json(_path(wid), {"last": stamp, "thread": tid, "converted": bool(st.get("converted")) or store.part_on(wid, "knowledge"), **keep_told})
    agent.start(wid, tid, port)
    return tid


def routine(port: int, every: int = 600) -> threading.Event | None:
    """Every 10 minutes, run the pass of each workspace whose night is due. Off under pytest. Set the event to stop."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return None
    stop = threading.Event()

    def look() -> None:
        while not stop.wait(every):
            now = datetime.now().astimezone()
            for ws in store.workspaces():
                try:
                    if due(_state(ws["id"]).get("last", ""), now):
                        check(ws["id"], port, now)
                except Exception as exc:  # tried again at the next look
                    print(f"Noctambulist of {ws['id']} did not run: {exc}", file=sys.stderr)
                if stop.is_set():
                    return

    threading.Thread(target=look, daemon=True, name="noctambulist-routine").start()
    return stop
