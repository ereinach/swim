"""Titles: a thread's title, named again as the conversation finds what it is about.

A thread starts with its first message's first line as its title. After the agent's first reply,
its 5th and its 15th, a step (steps.py) on Haiku reads the conversation and names it anew, in the
background. An exchange is one reply of the agent; `titled` on the thread keeps the last one it
was named at, so a turn that goes past one (a card, a failed turn) still names it on the next. A title the owner wrote stays: renaming a
thread sets `named` on it, and Swim then leaves the title alone.
"""
from __future__ import annotations

import sys
import threading

from . import goallink, steps, store

AT = (1, 5, 15)  # the exchanges after which a thread is named again
MODEL = "haiku"  # a title is a small job: the quick model, whatever the workspace's
MESSAGE_MAX = 1500  # characters of one message that the model reads
LENGTH = 70  # characters of a title, as store.create_thread cuts the first one

_naming: set[tuple[str, str]] = set()


def _step(goals: bool = False):
    import dspy  # takes seconds to import: only when a thread is named

    class ThreadToTitle(dspy.Signature):
        """Name a thread of work in a project: a short title that says what it is about, read in a
        list of threads. Fewer than 5 words: 4 at most, 2 or 3 when they say it. Name the subject or the goal, the way a ticket is titled ("Thread titles
        follow the conversation"), not the conversation ("Discussion about…"). No quotes, no final
        full stop. Keep the language the thread is written in."""
        thread: str = dspy.InputField(desc="the thread's title so far, then its messages in order")
        title: str = dspy.OutputField(desc=f"the title, 4 words at most, {LENGTH} characters at most")

    if not goals:
        return ThreadToTitle

    class ThreadToTitleAndGoal(ThreadToTitle):
        __doc__ = (ThreadToTitle.__doc__ or "") + """

        Then say which of the owner's goals this thread works toward, if any. Only when the thread clearly is the
        work of that goal, or a part of it: the same subject in the same project is not enough. In doubt, 0."""
        goals: str = dspy.InputField(desc="the owner's goals of the day and the week, numbered")
        goal: int = dspy.OutputField(desc="the number of the goal this thread works toward, 0 for none")

    return ThreadToTitleAndGoal


def _discussion(t: dict) -> str:
    said = "\n\n".join(f"[{m['who']}]\n{m['text'][:MESSAGE_MAX]}" for m in t["messages"])
    return f"[Title so far]\n{t['title']}\n\n{said}"


def _replies(t: dict) -> int:
    return sum(m["role"] == "agent" for m in t["messages"])


def _mark(t: dict) -> bool:
    n, done = _replies(t), t.get("titled") or 0
    return any(done < at <= n for at in AT)


def due(t: dict) -> bool:
    """Whether the thread is named again now: its agent has passed a mark of AT it was not named at."""
    return not t.get("named") and _mark(t)


def _offer(wid: str, t: dict) -> list[dict]:
    """The owner's goals the step may link the thread to (goallink.py), read at the same marks."""
    try:
        return goallink.offer(wid, t)
    except Exception:
        return []


def name(wid: str, tid: str) -> str | None:
    """Name the thread again and keep its new title. None when the owner named it meanwhile. The same step says
    which of the owner's goals the thread works toward, when today has a list (goallink.py): a thread the owner named
    is still read for that."""
    t = store.get_thread(wid, tid)
    replies = _replies(t)
    goals = _offer(wid, t)
    if goals:
        got = steps.run(_step(True), store.workspace(wid), MODEL, thread=_discussion(t), goals=goallink.lines(goals))
        goallink.took(wid, tid, goals, getattr(got, "goal", 0))
    else:
        got = steps.run(_step(), store.workspace(wid), MODEL, thread=_discussion(t))
    title = " ".join(str(got.title).split()).strip("\"'“”").rstrip(".")
    if not title:
        return None
    title = title[:LENGTH] + ("…" if len(title) > LENGTH else "")
    with store.lock:
        t = store.get_thread(wid, tid)
        if t.get("named"):
            if (t.get("titled") or 0) < replies:  # read for its goal: not again before the next mark
                t["titled"] = replies
                store.save_thread(t)
            return None
        t["titled"] = max(t.get("titled") or 0, replies)
        same = t["title"] == title
        if not same:
            t["title"] = title
        store.save_thread(t)
        if same:
            return None
    store.commit(wid, f"Title: {title}")
    return title


def start(wid: str, tid: str) -> bool:
    """Name the thread again in the background, if it is due. False when it is not."""
    with store.lock:
        t = store.get_thread(wid, tid)
        if (wid, tid) in _naming or not _mark(t) or (t.get("named") and not _offer(wid, t)):
            return False
        _naming.add((wid, tid))

    def run() -> None:
        try:
            name(wid, tid)
        except Exception as exc:  # the thread keeps its title
            print(f"swim: could not name thread {tid}: {exc}", file=sys.stderr)
        finally:
            _naming.discard((wid, tid))

    threading.Thread(target=run, daemon=True, name=f"title-{tid}").start()
    return True
