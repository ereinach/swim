"""Hiring a specialist: its setup, its clock, its scratchpad and its journal.

When an agent is hired (by the owner, or by Main for them), Swim opens a first thread with it,
"Set up <name>". The agent reads its own brief and turns what it asks for into what keeps it running:
- each "every Sunday…" into a repeating event of its own on the calendar (records, `agent`), which the
  clock fires into that thread, the agent's home;
- each "whenever…" into a habit, proposed in a habit block: only the owner turns one on;
- its first cheatsheet.
The setup turn runs on the model the owner picked when hiring. Afterwards the thread goes back to the
workspace's model, and so does all the agent's later work: its sub-threads inherit that.
The reply carries a setup card (`setup` on the message): what the agent now holds on the calendar and in habits.

A workspace may also hire one of Zero's general agents "adapted": a first thread, "Adapt <name> to <workspace>",
where the agent reads the project and writes its brief for it (agents.py, `brief.md` in its folder there).

Every specialist also keeps, in its folder for this project (agents.py, `overlay`, or its own folder):
- `scratchpad.md`: observations it writes for itself, read on every turn;
- `journal.md`: one dated line per turn, written by Swim, not by the agent, from the `Did:` line that
  ends its reply (else the thread's title). Its last lines are read on every turn, so it does not do twice
  what it did already.
Standard library only.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from . import agents, store

JOURNAL_READ = 30  # last lines of the journal read on every turn
SCRATCH_MAX = 4000  # characters of the scratchpad read on every turn
DID = re.compile(r"^[ \t]*Did:[ \t]*(.+?)[ \t]*$", re.M)


def folder(wid: str, a: dict) -> Path:
    """Where the agent keeps its scratchpad and journal: what it keeps about this project, or its own folder."""
    return agents.overlay(wid, a) or a["dir"]


# ------------------------------------------------------------------ setup

def brief(wid: str, a: dict) -> str:
    """What the agent is asked in its setup thread. Its first line is the thread's title."""
    return f"""Set up {a['name']}

You were just hired. Before any work, read your brief (in your instructions, under "Your brief") and set yourself up so that what it asks happens without anyone prompting you:

- **Times.** For everything the brief asks at a time or a rhythm ("every week", "every Sunday", "each morning"), add an event of your own on the calendar, with `"owner": "agent"`, `"agent": "{a['id']}"`, `"thread"` set to this thread, an `"rrule"` (an iCalendar RRULE such as `FREQ=WEEKLY;BYDAY=SU`) and a `"note"` that is the full instruction to your future self: what to look at, what to produce, where to put it. Pick a sensible hour if the brief gives none, and say which. When it fires, its note comes back to you here as a message.
- **Reactions.** For everything it asks when something happens ("whenever a thread is merged…"), propose a habit in a habit block, with `agent: {a['id']}` when it is about your own threads. The owner turns it on.
- **Your cheatsheet.** Write it: the page you want in front of you every time you work.
- **Your scratchpad.** Start it with what you noticed while reading, if anything.

Do not do the work itself yet: only the setup. Do not set an event for what the brief does not ask.

In your reply, say in a few lines what you set and when each event first comes due, and ask about what the brief left unclear."""


def start(wid: str, aid: str, port: int, model: str = "") -> str:
    """Open the agent's setup thread, on `model` for this first turn. Returns the thread's id."""
    from . import agent  # agent imports much of Swim
    a = agents.get(wid, aid)
    t = store.create_thread(wid, brief(wid, a), who="Swim", agent_id=aid, model=model)
    store.update_thread(wid, t["id"], setup=aid)
    agent.start(wid, t["id"], port)
    return t["id"]


def adaptation(wid: str, a: dict) -> str:
    """What a general agent is asked when a workspace hires it adapted. Its first line is the thread's title."""
    w = store.workspace(wid)
    return f"""Adapt {a['name']} to {w['name']}

This workspace, {w['name']}, just hired you from Zero, and asked that you adapt to it. Before any work, rewrite your brief for this project:

- **Read the project.** Its knowledge base (`project.md` first, if there is one) and what is in its folder, enough to know what it is, who it is for and how it is run.
- **Write your brief for it** in `{agents.overlay(wid, a)}/brief.md`, in markdown: your general brief (in your folder's `agent.md`), revised for this project. Keep what still holds, change what this project does differently, add what it needs that the general one does not say, cut what does not apply here. From now on you read this one here instead of your general one.
- **Leave the rest as it is.** Your skills, your cheatsheet and your habits are the same in every workspace that hired you: do not fork them for this one. What you learn about this project goes in `{agents.overlay(wid, a)}`, as usual.
- **Times.** If the brief for this project asks for a rhythm your calendar here does not hold yet, add an event of your own, as your instructions say, with `"thread"` set to this thread.

Do not do the work itself yet: only the brief. In your reply, say in a few lines what you changed from your general brief and why, and ask about what the project left unclear."""


def adapt(wid: str, aid: str, port: int, model: str = "") -> str:
    """Open the thread where a general agent rewrites its brief for this workspace. Returns the thread's id."""
    from . import agent  # agent imports much of Swim
    a = agents.get(wid, aid)
    if agents.overlay(wid, a) is None:
        raise ValueError("only a general agent hired in a workspace is adapted to it")
    t = store.create_thread(wid, adaptation(wid, a), who="Swim", agent_id=aid, model=model)
    store.update_thread(wid, t["id"], setup=aid)
    agent.start(wid, t["id"], port)
    return t["id"]


def clock(wid: str, aid: str) -> dict:
    """What keeps the agent running: its events still to come, and the habits of its threads."""
    from . import habits as hb, series  # records reads agents
    events = [{k: e[k] for k in ("id", "title", "start", "next", "says", "rrule", "note", "thread")}
              for e in series.upcoming(wid, agent=aid)]
    habits = [{"id": r["id"], **{k: r["fields"][k] for k in ("title", "when", "do", "what", "on")}}
              for _, r in hb.visible(wid) if r["fields"]["agent"] == aid]  # a general agent's, kept in Zero, too
    return {"events": events, "habits": habits}


# ------------------------------------------------------------------ the scratchpad and the journal

def did(text: str) -> tuple[str, str]:
    """The reply without its `Did:` line, and what that line says."""
    found = DID.findall(text)
    return (DID.sub("", text).strip(), found[-1]) if found else (text, "")


def note(wid: str, aid: str, what: str, tid: str) -> None:
    """Add one line to the agent's journal: when, what it did, in which thread."""
    try:
        a = agents.get(wid, aid)
    except (KeyError, ValueError):
        return
    path = folder(wid, a) / "journal.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    line = " ".join(what.split())[:300]
    with path.open("a", encoding="utf-8") as f:
        f.write(f"- {datetime.now().strftime('%Y-%m-%d %H:%M')} · {line} (thread {tid})\n")


def _tail(path: Path, n: int) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-n:])


def prompt(wid: str, a: dict) -> str:
    """What the agent reads on every turn about its scratchpad, its journal and its clock."""
    home = folder(wid, a)
    pad = agents._text(home / "scratchpad.md", SCRATCH_MAX)
    journal = _tail(home / "journal.md", JOURNAL_READ)
    c = clock(wid, a["id"])
    events = "\n".join(f"- `{e['id']}` {e['title']}: {e['says'] + ', next ' if e['says'] else ''}{e['next']}" for e in c["events"])
    habits = "\n".join(f"- {h['title']} ({'on' if h['on'] else 'off, proposed'})" for h in c["habits"])
    return f"""
### Your scratchpad (`{home}/scratchpad.md`)
Observations you keep for yourself: patterns you noticed, hunches to check, things to bring up later. Write to it whenever you notice something worth keeping; prune what is settled or stale. Keep it under a page.
{pad or "(empty)"}

### Your journal (`{home}/journal.md`, the last {JOURNAL_READ} lines)
What you did before, one line a turn. Read it before you start: do not do again what is done, nor say again what you said. Swim writes it, not you: end every reply with one line `Did: <what you did this turn, in a sentence>`.
{journal or "(empty: this is your first piece of work)"}

### Your calendar
Your events, which come back to you as messages when due, and the habits of your threads. Add an event with `"agent": "{a['id']}"` so it is yours; it is removed with you. To change or remove one that repeats, say which dates, as a person would: `"scope": "this"`, `"following"` or `"all"`, with `"occurrence"` (the date) for this and following.
{events or "(no event)"}
{habits or "(no habit)"}
"""
