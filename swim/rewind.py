"""Rewind: the owner takes a message of theirs back, changes it, or starts a new thread from it.

- Delete (`take_back`): the owner's last message leaves the thread, with the reply to it. The conversation goes back
  to before it (Claude Code's --resume-session-at, as agent.regenerate does).
- Edit (`take_back` with a text): the same, then the message is sent again as changed.
- Fork (`fork`): any message the owner wrote starts a sub-thread that knows the conversation up to that message, and
  nothing after it: a copy of the session cut there (--fork-session with --resume-session-at), or, where it cannot be
  copied (another runner, a reply from before Swim kept the place), a brief of the messages before it (branchoff.py).
  The thread it comes from is left as it is.

The files are never taken back: what the agent changed since stays, and the agent is told so.
A reply keeps what it takes (`turn` on the message: the messages it answered, the session and its place before them).
"""
from __future__ import annotations

import threading
import time

from . import agent, branchoff, commands, store

EDITED = ("(From Swim: the owner changed this message after you had answered it, so the conversation was taken back to "
          "before it. The files were not: your earlier attempt may already have changed them. Check before redoing work.)")
DELETED = ("(From Swim: the owner deleted the message they had sent before this one, and your reply to it, so the "
           "conversation was taken back to before them. The files were not: check what is there before you rely on it.)")
FORKED = ("(From Swim: this thread was forked from an earlier point of its parent's conversation, to try another way from "
          "there. The files are as the parent thread has them now, which may be further along than the conversation you "
          "remember. Check before redoing work.)")
STOP_WAIT = 20  # seconds a running turn is given to stop before the message is taken back


def _owners(m: dict) -> bool:
    """A message the owner wrote themselves: not Swim's (a retry, an event come due), not a recorded call."""
    return m["role"] == "user" and m.get("who") != "Swim" and not m.get("call")


def _answer(ms: list[dict], i: int) -> int | None:
    """The index of the reply that answered message `i`: the first one after it whose turn took it in."""
    return next((j for j in range(i + 1, len(ms)) if ms[j]["role"] == "agent" and i in ((ms[j].get("turn") or {}).get("sent") or [])), None)


def _mine(t: dict, i: int) -> dict:
    ms = t["messages"]
    if not (0 <= i < len(ms)) or not _owners(ms[i]):
        raise ValueError("Only a message you wrote can be deleted, edited or forked.")
    return ms[i]


def take_back(wid: str, tid: str, i: int, port: int, text: str | None = None) -> dict:
    """Take the owner's last message (index `i`) out of the thread, with the reply to it; with `text`, send it again
    as changed. Returns `{"text": what the message said, "thread": the thread}`."""
    _stop(wid, tid, i)
    with store.lock:
        t = store.get_thread(wid, tid)
        ms, m = t["messages"], _mine(t, i)
        if agent.running(t):
            raise ValueError("The agent is still working on it. Stop it first.")
        r = _answer(ms, i)
        if r is None and any(x["role"] == "agent" for x in ms[i + 1:]):
            raise ValueError("The reply to this message was written before Swim kept what it takes to go back to before it.")
        end = len(ms) if r is None else r
        if any(_owners(x) and not _same_turn(ms, r, j) for j, x in enumerate(ms[end:], end)):
            raise ValueError("Only the last message you sent can be deleted or edited. Fork an earlier one instead.")
        turn = ms[r].get("turn") if r is not None else None
        if turn:
            if not agent.can(wid, "regenerate"):
                raise ValueError(agent.ONLY_CLAUDE.format(what="Taking back a message the agent answered"))
            if turn.get("session") and not turn.get("at"):
                raise ValueError("The reply to this message was written before Swim kept what it takes to go back to before it.")
            for j in turn.get("sent", []):  # what went to the agent with it goes again
                if j < end and j != i and ms[j]["role"] == "user":
                    ms[j]["pending"] = True
            note = EDITED if text is not None else DELETED
            t["session_id"], t["at"], t["again"] = turn.get("session"), turn.get("at"), {"at": turn.get("at"), "note": note}
        was = " ".join([*("!!" + c for c in m.get("commands", [])), m.get("text", "")]).strip()
        t["messages"] = ms[:end]
        if text is not None:
            body, cmds = commands.parse(text)
            if not body and not m.get("files") and not cmds:
                raise ValueError("empty message")
            m.update(text=body, pending=True, edited=store.now())
            m.pop("commands", None), m.pop("off", None)
            if cmds:
                m["commands"] = cmds
                m["off"] = [n for n in cmds if n in commands.off(wid)] or None
            t["later"] = store.now() if "later" in cmds else None
        else:
            _remove(t, i)
        for k in ("auth_retry", "failed", "suggest_archive", "suggestion", "limit"):
            t.pop(k, None)
        t["needs_you"], t["why"], t["updated"] = False, "", store.now()
        store.save_thread(t)
    store.commit(wid, f"You {'edited' if text is not None else 'deleted'} a message: {t['title']}")
    return {"text": was, "thread": agent.start(wid, tid, port)}  # no-op when nothing waits to be sent


def _same_turn(ms: list[dict], r: int | None, j: int) -> bool:
    """Whether message `j` went to the agent in the same turn as the one taken back (they were queued together)."""
    return r is not None and j in ((ms[r].get("turn") or {}).get("sent") or [])


def _remove(t: dict, i: int) -> None:
    """Take message `i` out. What comes after it moves up by one: ids, and the indexes replies keep of what they answered."""
    ms = t["messages"]
    ms.pop(i)
    for n, m in enumerate(ms):
        m["id"] = n + 1
        if (m.get("turn") or {}).get("sent"):
            m["turn"]["sent"] = [j - (j > i) for j in m["turn"]["sent"] if j != i]


def _stop(wid: str, tid: str, i: int) -> None:
    """The agent is working on that very message: stop the turn, and wait for it to end (its partial reply is then
    taken back with the message)."""
    t = store.get_thread(wid, tid)
    if not agent.running(t) or (0 <= i < len(t["messages"]) and t["messages"][i].get("pending")):
        return
    agent.stop(wid, tid)
    until = time.time() + STOP_WAIT
    while agent.running(store.get_thread(wid, tid)) and time.time() < until:
        time.sleep(0.2)


def fork(wid: str, tid: str, i: int, port: int, text: str | None = None) -> dict:
    """Start a sub-thread of `tid` from the owner's message `i` (as written, or as `text`), knowing the conversation
    before it and nothing after. Returns the new thread."""
    t = store.get_thread(wid, tid)
    ms, m = t["messages"], _mine(t, i)
    body, cmds = commands.parse(m.get("text", "") if text is None else text)
    cmds = cmds or (list(m.get("commands") or []) if text is None else [])
    if not body and not m.get("files"):
        raise ValueError("empty message")
    r = _answer(ms, i)
    turn = (ms[r].get("turn") or {}) if r is not None else None
    if turn is None and not any(x["role"] == "agent" for x in ms[i + 1:]) and not agent.running(t):
        turn = {"session": t.get("session_id"), "at": t.get("at")}  # not answered yet: the conversation as it is now
    first = not any(x["role"] == "agent" for x in ms[:i])  # nothing was said before it
    copy = bool(turn and turn.get("session") and turn.get("at")) and agent.can(wid, "fork")
    new = store.create_thread(wid, body, tid, m.get("files"), model=t.get("model") or "", effort=t.get("effort") or "",
                              agent_id=t.get("agent_id") or "")
    with store.lock:
        new = store.get_thread(wid, new["id"])
        if cmds:
            new["messages"][0]["commands"] = cmds
            new["messages"][0]["off"] = [n for n in cmds if n in commands.off(wid)] or None
        new["fork_of"] = {"thread": tid, "message": i + 1}
        if copy:
            new["forked"] = {"session": turn["session"], "at": turn["at"], "dir": str(store.thread_dir(wid, t))}
            new["again"] = {"note": FORKED}
        elif first:  # the thread's own start: what it began from itself, a copy or a brief of its parent, or nothing
            new["forked"] = t.get("forked")
            if t.get("carried"):
                new["carried"] = t["carried"]
        else:
            new.update(forked=None, carrying=True, activity="Compacting the conversation before that message")
        store.save_thread(new)
    if not new.get("carrying"):
        return agent.start(wid, new["id"], port)

    def run() -> None:
        brief = branchoff.compact(wid, {**t, "messages": ms[:i]})
        store.update_thread(wid, new["id"], carrying=None, activity="",
                            carried={"thread": tid, "title": t["title"], "messages": i, "brief": brief})
        agent.start(wid, new["id"], port)

    threading.Thread(target=run, daemon=True, name=f"fork-{new['id']}").start()
    return new
