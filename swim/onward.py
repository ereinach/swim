"""Onward: the turn after a turn. An agent that was handed a plan carries it out without a prompt at each step.

A turn ends when its agent replies, and nothing started the next one: a plan of five steps took five messages of the
owner's. Now, when a turn ends well, Swim looks at what it already holds (the thread's plan, records; the reply's
cards) and, with no model, starts the next turn itself with one message, signed Swim and marked `onward`:
- **carry on**, when no card waits for the owner and the plan has steps still to do. A blocked step waits for the
  owner without holding the others;
- **fix what failed**, when a check of the reply failed: once. Failed again, the owner is asked, as before.

What ends it, so that it never runs on empty (`decide`):
- a card for the owner, a tool refused, an error, the session limit, the agent's word that the goal is met;
- a message waiting in the thread: the owner's comes first, and counts the turns from zero again;
- a turn of its own that finished no step, or ticked one with no check in its reply to show for it (the agent is not
  the only judge of its work): the thread is **stalled**;
- `most()` turns in a row (Zero's preference `onward_turns`, 10; 0 switches it all off): stalled too.
A stalled thread waits for the owner with why, never as if it were done (`why` "stalled", `stalled` on the thread's
`onward`, a card with Carry on). These turns are automated ones: they take their place in the line (waitline.py) and
wait while the owner's share of the subscription is all that is left (budget.py), whoever the agent.

    thread["onward"]   {"n": turns in a row, "done": [titles done when the last one started], "fix": bool, "stalled": why}

No model, standard library only.
"""
from __future__ import annotations

from . import blocks, records, store

MOST = 10  # turns in a row without a word from the owner
OPEN = ("todo", "run")  # a step its agent can still do; a blocked one is the owner's

CARRY = ("(From Swim: nobody wrote. Your last turn ended with steps of your plan still to do{blocked}, and the owner does "
         "not start each step: carry on with the next one, now. Do the work, check it, and end your reply with a "
         "checks block that shows it and your plan block with the steps brought up to date: a step ticked with no "
         "check to show for it does not count, and a turn that finishes no step is your last one by itself. If what "
         "remains truly needs the owner (a decision that is theirs, an access, money, something sent in their name), "
         "do not guess and do not wait in prose: ask with a card (questions, confirm, connect) or mark the step `[!]`, "
         "and Swim brings it to them. A step that is for a later day is no step: make it an event of your own on the "
         "calendar, and take it off the plan. This is turn {n} of {most} in a row.)")
FIX = ("(From Swim: nobody wrote. These checks of your last reply failed:\n{bad}\nFix what failed and run them again, "
       "before anything else, then carry on with your plan. A check is something you ran: one you could not run is not "
       "a failed check, find another way to check it (the browser, a request, a test) or say in your reply what is not "
       "verified. If they fail again, the owner is asked.)")
STALLED = {
    "idle": "The agent carried on by itself, and its last turn finished no step of the plan.",
    "unchecked": "The agent carried on by itself and ticked a step, with no check to show for it.",
    "most": "The agent carried on by itself for {most} turns in a row, the most it may.",
}


def most() -> int:
    """How many turns in a row an agent may take by itself, 0 for none, from Zero's preferences."""
    from . import settings
    try:
        return max(0, min(100, int(settings.preferences().get("onward_turns", MOST))))
    except (TypeError, ValueError):
        return MOST


def mine(pending: list[dict]) -> bool:
    """Whether every message a turn answers is one of these: a turn nobody asked for."""
    return bool(pending) and all(m.get("onward") for m in pending)


def steps(wid: str, tid: str) -> list[dict]:
    """The thread's plan, its own steps only: a task of the backlog tied to the thread is not one."""
    return [r["fields"] for r in records.find(wid, "task", thread=tid, plan=True)]


def decide(before: dict, t: dict, asks: dict, plan: list[dict], stopped: bool = False) -> dict:
    """What follows the turn that just ended, and sets `onward` on `t`. `before` is the thread as the turn ran (its
    `run`), `t` as it ends, `asks` the reply's cards, `plan` its steps (`steps`), `stopped` the turn's own word that
    it needs the owner or the goal is met. Gives {"say": the message that starts the next turn, "mark": what the page shows of it}, {"stalled": why}
    or {} when nothing follows."""
    sent = [m for i, m in enumerate(before.get("messages") or []) if i in ((before.get("run") or {}).get("sent") or [])]
    auto = mine(sent)
    was = (before.get("onward") or {}) if auto else {}
    t.pop("onward", None)
    top = most()
    if (not top or stopped or t.get("archived") or t.get("hidden") or t.get("limit") or t.get("failed")
            or any(m.get("pending") for m in t.get("messages") or [])):
        return {}
    if blocks.waits({k: v for k, v in asks.items() if k != "checks"}):
        return {}
    n, done = int(was.get("n") or 0), sorted(k["title"] for k in plan if k["status"] == "done")

    def stall(why: str) -> dict:
        t["onward"] = {"n": n, "stalled": STALLED[why].format(most=top)}
        return {"stalled": t["onward"]["stalled"]}

    def go(text: str, fix: bool = False) -> dict:
        t["onward"] = {"n": n + 1, "done": done, "fix": fix}
        return {"say": text, "mark": {"n": n + 1, "of": top, "fix": fix}}

    bad = [c for c in asks.get("checks") or [] if not c.get("ok")]
    if bad:
        if was.get("fix"):
            return {}  # failed twice: the owner's, with Fix it
        if n >= top:
            return stall("most")
        return go(FIX.format(bad="\n".join(f"- `{c.get('name', '')}`" + (f": {c['detail']}" if c.get("detail") else "") for c in bad)), fix=True)
    left = [k for k in plan if k["status"] in OPEN]
    if not left:
        return {}
    if auto and not was.get("fix"):  # a turn of its own must have moved the plan, and shown it
        ticked = set(done) - set(was.get("done") or [])
        if not ticked:
            return stall("idle")
        if not asks.get("checks"):
            return stall("unchecked")
    if n >= top:
        return stall("most")
    blocked = sum(k["status"] == "block" for k in plan)
    return go(CARRY.format(n=n + 1, most=top, blocked=f" ({blocked} blocked: the owner's, leave {'it' if blocked == 1 else 'them'})" if blocked else ""))


def say(wid: str, tid: str, text: str, mark: dict | None = None) -> None:
    """Put the message that starts the next turn in the thread: whoever follows the turn starts it (agent._tail)."""
    store.add_message(wid, tid, "Swim", "user", text, pending=True, extra={"onward": mark or {"n": 0}})
