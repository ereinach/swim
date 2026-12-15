"""Habits: when a Swim action happens, do something. See docs/HABITS.md.

    .swim/records/habit/<id>.json    a habit, a record like a task (records.py)
    .swim/runs/habits.jsonl          what each habit did, and what its commands printed (not committed)

Swim says what happened with `happened(wid, action, ...)`, from the one place each action is made:
a thread started, the owner replied, a turn ended, a thread merged or archived, a task created, done or
blocked, an event came due, a command an agent ran. Every habit that listens to it, is on and matches,
then does one of four things:
- run: a shell command, with no model, in the thread's copy of the folder (or the folder);
- remind: a line the thread's agent reads at the start of its next turn;
- ask: a message to the thread's agent, which takes a turn on it (a new thread with Main if there is none);
- tell: an alert to the owner, through the calendar (an event for now).

A habit applies to its workspace, or, kept in Zero with `everywhere`, to every workspace; with `agent`,
to that agent's threads only. A general agent's habits are kept in Zero and apply wherever it is hired. Safety: only the owner turns a habit on (an agent's write leaves it off),
and what a habit does never sets off another habit.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from datetime import datetime

from . import records, store

ACTIONS = {
    "thread.started": "a thread is started, with its first message",
    "thread.replied": "the owner replies in a thread",
    "turn.ended": "an agent's turn ends",
    "thread.merged": "a thread's work is merged",
    "thread.archived": "a thread is archived",
    "branch.pushed": "the owner pushes the folder's branch to its remote",
    "task.created": "a task is added to the backlog",
    "task.done": "a task is done",
    "task.blocked": "a task is blocked",
    "event.due": "an event of the calendar comes due",
    "command.run": "an agent runs a shell command",
    "mail.waiting": "someone of the workspace waits for a reply to their email, where the H2H slider is on Drafts",
}
WHO = "Habit"  # what a habit writes is signed so; nothing signed so sets off a habit
_quiet = threading.local()  # set while a habit acts: what it does sets off nothing
PORT = int(os.environ.get("SWIM_PORT", "4747"))


# Habits Swim suggests, which the owner adds with a click (Preferences); each is off until they do.
SUGGESTED = [
    {"title": "Rehash pyenv after an install", "when": "command.run", "do": "run", "what": "pyenv rehash",
     "match": r"\b(pip3?|pipx|uv tool|pyenv)\s+install\b", "note": "A new command is found by the terminals right away."},
    {"title": "Link a new thread to the backlog", "when": "thread.started", "do": "remind",
     "what": "Check the backlog for a task this thread belongs to and, if there is one, set its thread to this one."},
    {"title": "Run the tests after a merge", "when": "thread.merged", "do": "ask",
     "what": "Run the project's tests on what was just merged and say if anything broke."},
    # It runs in the thread's worktree: the branch pushed is the folder's own, the one threads merge into
    {"title": "Push to the remote after a merge", "when": "thread.merged", "do": "run",
     "what": "git push --quiet origin \"$(git -C \"$(git worktree list --porcelain | sed -n '1s/^worktree //p')\" branch --show-current)\"",
     "note": "The folder's branch reaches its remote (GitHub…) at each merge: a backup off this computer, and the public copy of an open-source project. One that fails (offline) leaves it to the next merge."},
]


def _general(wid: str, aid: str | None) -> bool:
    """Whether `aid` is a general agent as this workspace sees it: its habits are kept in Zero."""
    from . import agents  # agents reads records
    try:
        return bool(aid) and aid != "main" and agents.get(wid, aid)["scope"] == "global"
    except (KeyError, ValueError):
        return False


def _zeros(wid: str) -> list[dict]:
    """Zero's habits that apply in another workspace: the `everywhere` ones, and those of the general agents it hired."""
    if wid == "zero":
        return []
    on = store.general(wid) or set()
    return [r for r in records.find("zero", "habit")
            if r["fields"]["everywhere"] or (f"agent:{r['fields']['agent']}" in on and _general(wid, r["fields"]["agent"]))]


def mine(wid: str, action: str, agent_id: str = "") -> list[dict]:
    """The habits that are on and listen to this action, in this workspace and from Zero (`_zeros`)."""
    found = records.find(wid, "habit") + _zeros(wid)
    out = []
    for r in found:
        f = r["fields"]
        if f["on"] and f["when"] == action and (not f["agent"] or f["agent"] == (agent_id or "main")):
            out.append(r)
    return out


def listens(wid: str, action: str, agent_id: str = "") -> bool:
    return bool(mine(wid, action, agent_id))


def happened(wid: str, action: str, text: str = "", thread: str | None = None, by: str = "", **facts) -> int:
    """An action happened: let the habits that listen to it act. Never raises. Returns how many acted.

    `text` is what a habit's `match` is searched in: the command, the message, the thread's or the
    task's title. `by` is who made it happen: nothing a habit did sets off another habit."""
    if getattr(_quiet, "on", False) or by.startswith(WHO):
        return 0
    try:
        t = store.get_thread(wid, thread) if thread else None
    except KeyError:
        t = None
    acted = 0
    try:
        for r in mine(wid, action, (t or {}).get("agent_id") or ""):
            f = r["fields"]
            try:
                if f["match"] and not re.search(f["match"], text or "", re.I):
                    continue
            except re.error:
                continue
            acted += 1
            _act(wid, r, action, text, t, facts)
    except Exception as exc:  # a habit must never stop what set it off
        print(f"Habits of {wid} on {action}: {exc}", file=sys.stderr)
    return acted


def _log(wid: str, entry: dict) -> None:
    path = store.state_dir(wid) / "runs" / "habits.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": store.now(), **entry}) + "\n")


def _act(wid: str, r: dict, action: str, text: str, t: dict | None, facts: dict) -> None:
    f, sign = r["fields"], f"{WHO}: {r['fields']['title']}"
    what = f["what"].strip()
    said = f"{action}" + (f" ({' '.join(text.split())[:300]})" if text else "")
    _log(wid, {"habit": r["id"], "action": action, "do": f["do"], "thread": t and t["id"], "text": text[:300]})
    _quiet.on = True
    try:
        if f["do"] == "run":
            threading.Thread(target=_run, args=(wid, r["id"], what, t), daemon=True, name="habit").start()
        elif f["do"] == "remind" and t:
            with store.lock:
                t = store.get_thread(wid, t["id"])
                t["reminders"] = [*(t.get("reminders") or []), f"{f['title']}: {what}"][-10:]
                store.save_thread(t)
        elif f["do"] == "ask":
            from . import agent  # agent imports much of Swim, habits among them
            body = f"{sign}, after {said}.\n\n{what}"
            tid = t["id"] if t else store.create_thread(wid, body, who=sign)["id"]
            if t:
                store.add_message(wid, tid, sign, "user", body, pending=True)
            threading.Thread(target=agent.start, args=(wid, tid, PORT), daemon=True, name="habit").start()
        elif f["do"] == "tell":
            records.create(wid, "event", {"title": f["title"], "start": datetime.now().strftime("%Y-%m-%dT%H:%M"),
                                          "note": f"{what}\n\nAfter {said}.".strip(), "thread": t and t["id"]}, by=sign)
    finally:
        _quiet.on = False


def _run(wid: str, rid: str, command: str, t: dict | None) -> None:
    try:
        cwd = store.thread_dir(wid, t) if t else store.workspace(wid)["path"]
        p = subprocess.run(command, shell=True, cwd=cwd, capture_output=True, text=True, timeout=120)
        _log(wid, {"habit": rid, "ran": command, "code": p.returncode, "out": (p.stdout + p.stderr)[-2000:]})
    except Exception as exc:
        _log(wid, {"habit": rid, "ran": command, "error": str(exc)})


def reminders(wid: str, tid: str, t: dict) -> str:
    """What the thread's habits asked its agent to keep in mind, for its next turn, once. Taken off `t`,
    the thread as the caller holds it and saves it."""
    got = t.pop("reminders", None)
    return "" if not got else "Swim reminds you, from the owner's habits:\n" + "\n".join(f"- {x}" for x in got)


# ------------------------------------------------------------------- proposals
# An agent proposes a habit, or a change to one, in a `habit` block of its reply (blocks.py). Nothing is
# stored: the card shows it with Add to habits and Dismiss, after `review` has looked at it and, in the
# background, `check_later` has set it against the principles. Only the owner's click stores it (`decide`).

FIELDS = ("title", "when", "match", "do", "what", "everywhere", "agent", "note")
DOES = {"run": "Run", "remind": "Remind the agent", "ask": "Ask the agent", "tell": "Alert you"}
BROAD = ("command.run", "turn.ended", "thread.replied")  # actions that happen all the time


def visible(wid: str) -> list[tuple[str, dict]]:
    """Every habit that applies in this workspace, with the workspace it is kept in: its own, and Zero's (`_zeros`)."""
    return [(wid, r) for r in records.find(wid, "habit")] + [("zero", r) for r in _zeros(wid)]


def says(f: dict) -> str:
    """A habit in one line."""
    return (f"When {ACTIONS.get(f['when'], f['when'])}" + (f" and it matches `{f['match']}`" if f["match"] else "")
            + f": {DOES.get(f['do'], f['do'])} `{f['what']}`")


def review(wid: str, p: dict) -> dict:
    """A proposed habit as the card shows it: what it would be, what it changes, why it cannot be added,
    and what it clashes with, found without a model. `check` says whether the principles are still to be read."""
    given = {k: p[k] for k in FIELDS if k in p and (p[k] != "" or k in ("match", "note", "agent"))}
    was = home = None
    if p.get("id"):
        for w, r in visible(wid):
            if r["id"] == p["id"]:
                home, was = w, r
    problems: list[str] = []
    if p.get("id") and not was:
        problems.append(f"There is no habit {p['id']} here to change.")
    base = was["fields"] if was else {"match": "", "note": "", "everywhere": False, "agent": None}
    fields = {**{k: v for k, v in base.items() if k in FIELDS}, **given}
    fields["agent"] = fields.get("agent") or None
    if was and "everywhere" in given and bool(given["everywhere"]) != bool(was["fields"]["everywhere"]):
        problems.append("A habit does not move between this workspace and every workspace: propose a new one.")
        fields["everywhere"] = was["fields"]["everywhere"]
    home = home or ("zero" if fields.get("everywhere") or _general(wid, fields["agent"]) else wid)  # a general agent's follow it
    problem = records.check(home, "habit", {**fields, "on": True}, was["id"] if was else "")
    if problem:
        problems.append(problem)
    diff = []
    if was:
        for k in FIELDS:
            old, new = was["fields"][k], fields.get(k)
            if (old or "") != (new or ""):
                show = (lambda v: ACTIONS.get(v, v)) if k == "when" else (lambda v: DOES.get(v, v)) if k == "do" else (lambda v: v)
                diff.append({"field": {"when": "When", "match": "Matching", "do": "Does", "what": "What", "everywhere": "Everywhere",
                                       "agent": "Only for", "note": "Note", "title": "Title"}[k],
                             "was": str(show(old) if old not in (None, "") else "nothing"), "now": str(show(new) if new not in (None, "") else "nothing")})
        if not diff and not problems:
            problems.append("It changes nothing.")
    warnings = [] if problems else _warnings(wid, fields, was["id"] if was else "")
    return {**{k: fields.get(k) for k in FIELDS}, "id": was["id"] if was else None, "home": home,
            "when_text": ACTIONS.get(fields.get("when"), fields.get("when")), "diff": diff, "off": bool(was and not was["fields"]["on"]),
            "problems": problems, "warnings": warnings, "check": "skipped" if problems else "pending", "state": None}


def _warnings(wid: str, f: dict, own: str) -> list[dict]:
    """What a habit clashes with that needs no model: another habit that says the same or works alongside it,
    one that runs without asking for a reason, one that fires all the time, an agent that is not there."""
    out = []
    same = lambda a, b: " ".join(str(a).lower().split()) == " ".join(str(b).lower().split())
    for _, r in visible(wid):
        o = r["fields"]
        if r["id"] == own or o["when"] != f["when"]:
            continue
        state = "" if o["on"] else " (it is off)"
        overlap = not o["match"] or not f["match"] or same(o["match"], f["match"])
        if o["do"] == f["do"] and same(o["what"], f["what"]) and overlap:
            out.append({"source": "habit", "text": f"“{o['title']}”{state} already does this."})
        elif o["on"] and o["do"] == f["do"] == "run" and overlap:
            out.append({"source": "habit", "text": f"“{o['title']}” also runs a command on the same action: both would run at once."})
        elif o["on"] and o["do"] == f["do"] == "ask" and overlap:
            out.append({"source": "habit", "text": f"“{o['title']}” also asks the agent for a turn on the same action."})
    if f["do"] == "run":
        from . import gate  # the floor the agents' own shell commands are held to
        why = gate.risk("Bash", {"command": f["what"]}, [])
        if why:
            out.append({"source": "risk", "text": f"It runs without asking you. {why}"})
    if f["when"] in BROAD and not f["match"] and f["do"] != "remind":
        out.append({"source": "cost", "text": "It fires every time: " + (
            "each one asks the agent for a model turn, which adds up on your subscription. " if f["do"] == "ask" else "")
            + "A match filter narrows it."})
    if f["agent"] and f["agent"] != "main":
        from . import agents
        try:
            agents.get(wid, f["agent"])
        except KeyError:
            out.append({"source": "agent", "text": f"There is no agent “{f['agent']}” here: it would never fire."})
    return out


def conflicts_with_principles(ws: dict, proposal: dict, principles: str, others: str) -> list[dict]:
    """One model call: where the proposed habit goes against the workspace's principles or works against another
    habit. `[{source: "principle" | "habit", text}]`, empty when nothing does."""
    from . import steps
    import dspy

    class HabitAgainstRules(dspy.Signature):
        """A habit is a rule an owner gives their software: when something happens (an action), it runs a command,
        reminds an agent, asks an agent to take a turn, or alerts the owner, by itself. Read the proposed habit against
        the workspace's principles and its other habits. Report where the habit would make an agent or Swim break a
        principle, defeat what a principle is for, or contradict another habit (they would undo or fight each other).
        Real conflicts only: no style remarks, no what-ifs, nothing a principle does not say. Quote the rule's own words
        when it helps. One short plain sentence each, naming the principle or the habit."""
        habit: str = dspy.InputField(desc="the proposed habit, as a sentence")
        principles: str = dspy.InputField(desc="the workspace's principles, as the owner wrote them")
        other_habits: str = dspy.InputField(desc="the habits that are on, one per line, or none")
        principle_conflicts: list[str] = dspy.OutputField(desc="each principle the habit goes against, and how; none when it does not")
        habit_conflicts: list[str] = dspy.OutputField(desc="each other habit it contradicts, and how; none when it does not")

    got = steps.run(HabitAgainstRules, ws, habit=says(proposal), principles=principles, other_habits=others or "none")
    return [*({"source": "principle", "text": " ".join(str(x).split())} for x in got.principle_conflicts if str(x).strip()),
            *({"source": "habit", "text": " ".join(str(x).split())} for x in got.habit_conflicts if str(x).strip())]


def check_later(wid: str, tid: str, mid: int) -> None:
    """Set the habits proposed in a message against the principles, in the background. The card shows it when it is back."""
    threading.Thread(target=_check, args=(wid, tid, mid), daemon=True, name="habit-check").start()


def _item(t: dict, mid: int, k: int) -> dict:
    m = next(m for m in t["messages"] if m["id"] == mid)
    return m["habits"][k]


def _check(wid: str, tid: str, mid: int) -> None:
    try:
        t = store.get_thread(wid, tid)
        n = len(_item_list(t, mid))
        principles = store.read_doctrine(wid).strip()
        ws = store.workspace(wid)
    except (KeyError, StopIteration):
        return
    for k in range(n):
        p = _item(t, mid, k)
        if p["check"] != "pending":
            continue
        others = "\n".join(f"- {says(r['fields'])}" for _, r in visible(wid) if r["fields"]["on"] and r["id"] != p["id"])
        try:
            found = conflicts_with_principles(ws, p, principles, others) if principles or others else []
        except Exception as exc:
            print(f"A habit of {wid} was not checked against its principles: {exc}", file=sys.stderr)
            found = None
        with store.lock:
            try:
                t = store.get_thread(wid, tid)
                it = _item(t, mid, k)
            except (KeyError, StopIteration, IndexError):
                return
            it["check"] = "unavailable" if found is None else "done"
            it["warnings"] = [*it["warnings"], *(found or [])]
            store.save_thread(t)


def _item_list(t: dict, mid: int) -> list[dict]:
    return next(m for m in t["messages"] if m["id"] == mid).get("habits") or []


def decide(wid: str, tid: str, mid: int, k: int, do: str) -> dict:
    """The owner's answer to a proposed habit: add it (a new habit, or the change to one) or dismiss it."""
    if do not in ("add", "dismiss"):
        raise ValueError("a habit is added or dismissed")
    with store.lock:
        t = store.get_thread(wid, tid)
        try:
            p = _item(t, mid, k)
        except (StopIteration, IndexError):
            raise KeyError(mid) from None
        if p["state"]:
            raise ValueError("this habit was answered already")
        if do == "dismiss":
            p["state"] = "dismissed"
        else:
            if p["problems"]:
                raise ValueError(p["problems"][0])
            fields = {**{f: p[f] for f in FIELDS}, "on": True}  # the owner's click is what turns a habit on
            r = records.update(p["home"], "habit", p["id"], fields, by="you") if p["id"] else \
                records.create(p["home"], "habit", fields, by="you")
            p["state"], p["habit"] = "updated" if p["id"] else "added", r["id"]
        store.save_thread(t)
    return t


def prompt(wid: str) -> str:
    """What an agent is told about habits: those there are, and how to propose one."""
    listed = "\n".join(f"- `{r['id']}` ({'on' if r['fields']['on'] else 'off'}) {r['fields']['title']}: {says(r['fields'])}"
                       for _, r in visible(wid))
    return f"""
## Habits
The owner's habits: when a Swim action happens, Swim does something by itself (run a command, remind you, ask you for a turn, alert the owner).{" Those there are:" + chr(10) + listed if listed else " There is none yet."}
- When the owner says "whenever …, always …", or corrects you twice the same way after the same action, propose a habit, or a change to one, with a habit block in your reply. Never write the record yourself. Swim shows it with Add to habits and Dismiss, after checking it against the habits and the principles, and stores nothing until the owner adds it: say in a line what it would do and why.
```habit
Rehash pyenv after an install
when: command.run
match: \\b(pip3?|pipx)\\s+install\\b
do: run
what: pyenv rehash
note: A new command is found by the terminals right away.
```
- The first line is its title. Then `when:` ({", ".join(ACTIONS)}), `match:` (a pattern searched in the action's text, the command or the title; leave it out for every time), `do:` (run a shell command, remind you on your next turn, ask you for a turn, or tell the owner) and `what:` (the command, or the instruction). Optional: `note:`, `everywhere: true` for every workspace, `agent: <id>` for one agent's threads only. To change a habit that exists, add `id: <its id>` and name only what changes.
"""
