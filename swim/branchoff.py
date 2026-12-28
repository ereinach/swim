"""Branch off: a message the owner sends with Cmd+Shift (Ctrl+Shift elsewhere) starts a new thread instead of
replying, and that thread knows the conversation it comes from.

The new thread is a sub-thread: its branch starts from this one's and merges back into it. Its first message
is the owner's. What it knows of the thread before depends on how much of the context that thread fills:
- under COMPACT_AT of the window, at rest: a copy of the whole conversation (Claude Code's fork, as any
  sub-thread gets, agent.py `_fork_of`);
- past it, or while the thread works (its conversation is half written), or with no conversation yet: the
  conversation compacted by one step (steps.py) into a brief, given to the new thread's agent with its prompt
  (`carried` on the thread, agent.py). Until the brief is written, the thread waits (`carrying`).
"""
from __future__ import annotations

import sys
import threading

from . import agent, commands, history, records, steps, store

COMPACT_AT = 0.08  # the share of the context window past which the conversation is compacted, not copied
BRIEF_MAX = 12000  # the most characters of a brief given to the agent


def _step():
    import dspy  # takes seconds to import: only when a brief is written

    class ThreadToBrief(dspy.Signature):
        """Compact a conversation between the owner and their agent into the brief a new agent reads before it
        takes over. It must be able to carry on as if it had been there: what the work is, what was decided and
        why, what was done (the files and the places), where it stands, what is open or was promised, and what the
        owner prefers or refused. Keep names, paths, commands, numbers and errors exact. End with "Ruled out" when
        there is something to say there: each cause or approach that was checked and found wrong, one line each
        with what showed it, so the new agent does not start there again; only what the conversation's own
        evidence settled. Drop greetings, the account of the attempts themselves, and anything said twice.
        Plain markdown, short lines."""
        thread: str = dspy.InputField(desc="the conversation: its messages in order, then its plan and the state of its branch")
        brief: str = dspy.OutputField(desc="the brief, in markdown")

    return ThreadToBrief


def compact(wid: str, t: dict) -> str:
    """The conversation as a brief: one step; if it fails, the last reply and the plan, as agent.fresh gives them."""
    try:
        return str(steps.run(_step(), store.workspace(wid), thread=history._discussion(wid, t)).brief).strip()[:BRIEF_MAX]
    except Exception as exc:
        print(f"Thread {t['id']} could not be compacted, its last reply goes instead: {exc}", file=sys.stderr)
    last = next((m["text"] for m in reversed(t["messages"]) if m["role"] == "agent"), "")
    mark = {"done": "x", "run": "~", "block": "!"}
    plan = "\n".join(f"- [{mark.get(k['status'], ' ')}] {k['title']}" for k in records.plan(wid, t["id"]))
    return f"Its last reply:\n\n{last[:6000]}" + (f"\n\nIts plan:\n{plan}" if plan else "")


def copies(t: dict, wid: str | None = None) -> bool:
    """Whether the new thread gets a copy of the whole conversation rather than a brief.
    Never on a runner that cannot copy a conversation (Codex): it gets the brief."""
    ctx = t.get("context") or {}
    frac = ctx["used"] / ctx["window"] if ctx.get("used") and ctx.get("window") else 0.0
    return bool(t.get("session_id")) and not agent.running(t) and frac < COMPACT_AT and (wid is None or agent.can(wid, "fork"))


def branch_off(wid: str, tid: str, text: str, files: list[dict], port: int, cmds: list[str] | None = None,
               go: bool = False) -> dict:
    """Start a sub-thread of `tid` with the owner's message, carrying the conversation over. Returns the new thread."""
    t = store.get_thread(wid, tid)
    new = store.create_thread(wid, text, tid, files, model=t.get("model") or "", effort=t.get("effort") or "",
                              agent_id=t.get("agent_id") or "")
    copy = copies(t, wid)
    with store.lock:
        new = store.get_thread(wid, new["id"])
        if go:  # the owner's !!go (commands.given)
            new["messages"][0]["go"] = True
        if cmds:  # !! commands, as a reply keeps them (routes/threads.py `_send`)
            new["messages"][0]["commands"] = cmds
            new["messages"][0]["off"] = [n for n in cmds if n in commands.off(wid)] or None
        if not copy:
            new.update(forked=None, carrying=True, activity="Compacting the thread it comes from")
        store.save_thread(new)
    if copy:
        return agent.start(wid, new["id"], port)  # its first turn forks the parent's conversation

    def run() -> None:
        brief = compact(wid, store.get_thread(wid, tid))
        store.update_thread(wid, new["id"], carrying=None, activity="",
                            carried={"thread": tid, "title": t["title"], "messages": len(t["messages"]), "brief": brief})
        agent.start(wid, new["id"], port)

    threading.Thread(target=run, daemon=True, name=f"branch-off-{new['id']}").start()
    return new
