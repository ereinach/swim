"""Friction: where the agents' work rubbed, kept as it happens, so Noctambulist learns from it across threads.

An agent sees its own thread only: the same mistake made in ten threads is ten single mistakes to it, and a principle
is proposed only when the owner corrects the same thing twice in one conversation. Friction is the view from above.
Swim notes each rub when it happens, with no model (`note`), one entry of `KINDS` per kind:

    refused     a tool call the owner refused (permissions.answer)
    check       a reply whose checks block holds a failed check (agent._finish)
    stalled     a turn that carried on by itself and got nowhere (onward.py, from agent._finish)
    error       a turn that ended on an error that does not pass by itself (agent._failed)
    corrected   a message of the owner's that reads as a correction (`CORRECTION`): not noted, found in the threads
                when the night comes (`corrections`); a candidate only, the agent reads the passage and judges

Each night Noctambulist asks `gather` for the last `WINDOW` days, what is new since its last pass marked so, and its
Main's turn looks for what repeats across threads and proposes where the lesson goes, as actions the owner applies
with a click (`brief`): a principle, or a line for a specialist's cheatsheet or a skill (the `lesson` action,
actions.py), each with its count and pointers to where it happened. Nothing new, or friction in one thread only: nothing.

    .swim/runs/friction.json   {"items": [{kind, thread, message, what, agent, at}]}, the last KEEP days

A pointer and a few words each, never the conversation. Out of git. Standard library only.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

from . import sources, store

KINDS = {  # in the order the night's message lists them
    "corrected": "The owner may be correcting the agent",
    "refused": "Tool calls the owner refused",
    "check": "Checks that failed",
    "stalled": "Turns that carried on by themselves and stalled",
    "error": "Turns that ended on an error",
}
KEEP = 14  # days an entry is kept
WINDOW = 7  # days a night looks back, so a pattern over several days shows
MOST = 12  # entries listed per kind, the newest first
CLIP = 160  # characters of an entry's words

# What a correction sounds like, in the owner's languages. Wide on purpose: the agent reads the passage and judges.
CORRECTION = re.compile(
    r"\b(no[,.! ]|nope|wrong|not what|that'?s not|that is not|i said|i told you|i asked|as i said|again\b|once more|"
    r"don'?t|do not|never|always|stop |instead|why did you|why are you|you forgot|you didn'?t|you did not|"
    r"should(n'?t| not)? have|"
    r"non[,.! ]|pas ça|pas ca|encore une fois|je t'ai dit|j'ai dit|j'avais dit|jamais|toujours|arrête|arrete|"
    r"plutôt|plutot|pourquoi (as-tu|tu as)|tu as oublié|tu n'as pas)", re.I)


def _path(wid: str):
    return store.state_dir(wid) / "runs" / "friction.json"


def _since(now: datetime, days: int) -> str:
    return (now - timedelta(days=days)).isoformat(timespec="seconds")


def _words(text: str) -> str:
    return " ".join(str(text or "").split())[:CLIP]


def note(wid: str, tid: str, kind: str, what: str, message: int | None = None) -> None:
    """Keep one rub: what happened in a few words, and where (the thread, and its message when known; else the last
    one said there). Never fails the caller: it is called from the middle of a turn."""
    try:
        with store.lock:
            t = store.get_thread(wid, tid)
            if t.get("hidden") or t.get("quick"):
                return
            now = datetime.now().astimezone()
            data = store.read_json(_path(wid), None) or {}
            items = [i for i in data.get("items") or [] if i.get("at", "") > _since(now, KEEP)]
            items.append({"kind": kind, "thread": tid, "message": message or len(t.get("messages") or []) or None,
                          "what": _words(what), "agent": t.get("agent_id") or "", "at": now.isoformat(timespec="seconds")})
            _path(wid).parent.mkdir(parents=True, exist_ok=True)
            store.write_atomic(_path(wid), json.dumps({"items": items}, ensure_ascii=False, indent=1))  # quiet: no page shows it
    except Exception:
        pass


def corrections(wid: str, since: str, skip: str = "") -> list[dict]:
    """The owner's messages since `since` that read as a correction of the agent: said after a reply, never a
    thread's first words. Candidates only."""
    out = []
    for t in store.list_threads(wid):
        if t["id"] == skip or t.get("hidden") or t.get("quick") or t.get("updated", "") <= since:
            continue
        replied = False
        for m in t["messages"]:
            if m.get("role") == "agent":
                replied = True
            elif (replied and m.get("who") == "You" and m.get("time", "") > since
                  and CORRECTION.search(m.get("text") or "")):
                out.append({"kind": "corrected", "thread": t["id"], "message": m["id"], "what": _words(m["text"]),
                            "agent": t.get("agent_id") or "", "at": m["time"]})
    return out


def gather(wid: str, last: str, now: datetime | None = None, skip: str = "") -> dict | None:
    """The friction of the last WINDOW days, for the night's message: {"kinds": {kind: [entries, newest first, `new`
    on those since `last`, `title` their thread's]}, "new", "threads"}. None when nothing is new since `last` (the
    last pass, "" for never), or when it all happened in one thread: nothing to compare, no turn to spend."""
    now = now or datetime.now().astimezone()
    since = _since(now, WINDOW)
    titles = {t["id"]: t["title"] for t in store.thread_heads(wid) if not (t.get("hidden") or t.get("quick"))}
    noted = [i for i in (store.read_json(_path(wid), None) or {}).get("items") or [] if i.get("kind") in KINDS]
    items = [{**i, "new": not last or i["at"] > last, "title": titles[i["thread"]]}
             for i in [*noted, *corrections(wid, since, skip)]
             if i.get("at", "") > since and i["thread"] != skip and i["thread"] in titles]
    if not any(i["new"] for i in items) or len({i["thread"] for i in items}) < 2:
        return None
    items.sort(key=lambda i: i["at"], reverse=True)
    return {"kinds": {k: [i for i in items if i["kind"] == k] for k in KINDS if any(i["kind"] == k for i in items)},
            "new": sum(i["new"] for i in items), "threads": len({i["thread"] for i in items})}


def brief(wid: str, found: dict, principles: bool = True, specialists: bool = True) -> list[str]:
    """The Friction section of Noctambulist's message: what was gathered, and what to make of it."""
    lines = ["", f"## Friction (how the agents' work went, the last {WINDOW} days)",
             "Where the work rubbed, noted by Swim as it happened, with no model. You see every thread; each agent saw only "
             "its own. Lines marked **new** came since the last pass; the others are there so that what repeats over several "
             "days shows. Read the passages that look alike (the source route) and look for one cause in two threads or more: "
             "an instruction the agents lack or misread, a check that keeps failing the same way, a tool the owner keeps "
             "refusing, a correction the owner had to make again. A line under the first heading is only a candidate: "
             "the owner's words matched a pattern, and may correct nothing."]
    for kind, items in found["kinds"].items():
        threads = len({i["thread"] for i in items})
        lines += ["", f"### {KINDS[kind]} ({len(items)} in {threads} thread{'s' * (threads != 1)})"]
        for i in items[:MOST]:
            ref = sources.ref("thread", wid, i["thread"], part=str(i["message"]) if i.get("message") else None)
            who = f" (with `{i['agent']}`)" if i.get("agent") else ""
            lines.append(f"- {'**new** · ' if i['new'] else ''}{i['title']}{who}: {i['what']} → `{ref}`")
        if len(items) > MOST:
            lines.append(f"- and {len(items) - MOST} more, older")
    ways = []
    if principles:
        ways.append("- how every agent here works: `- principle: <the rule, as it will read>`, with `source:` the pointer to the clearest passage;")
    if specialists:
        ways += ["- what one specialist should know: `- lesson: <the line, as it will read>` with `agent: <its id>` (a line of its cheatsheet);",
                 "- how a skill is used: `- lesson: <the line>` with `skill: <its id>` (a line under that skill's Lessons);"]
    ways.append("- a defect to fix rather than an instruction to give (a test that keeps breaking, a bug): `- task: <what to fix>`.")
    lines += ["", "For each pattern, propose one change in your actions block, where it will be read the next time:", *ways,
              "Give each one `note: seen <N> times in <M> threads`, and in your reply, above the block, one line per proposal: "
              "the pattern in a few words, then two or three of its passages as links, so the owner can check before they click. "
              "Change nothing yourself here. Never propose what the principles already say, what you proposed in this thread "
              "before (applied or skipped), or a rule drawn from one case. Most nights nothing repeats: then say "
              "\"No pattern in the friction\" in one line and propose nothing."]
    return lines
