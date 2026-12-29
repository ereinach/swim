"""Goal links: which threads work toward the owner's goals, so a workspace's Home shows those and leaves the side
quests in Threads.

The list is the owner's (day.py): today's goals, and the goals of the week. A thread is on it when
- a task of the list names it (`thread`, `origin`, a step of its plan under the task, else one hop of links.py, as
  "My day" finds a goal's threads): today's goals of this workspace, and the tasks this week's days put under a goal
  of the week still open;
- or the thread itself says which goal it is for (`goal` on the thread: `{"task": <id>}` or `{"week": <goal id>}`),
  written by Swim when the thread is named (titles.py asks the same step, `offer`, `took`) or by the owner on the
  thread's page (`goal_by` "you": Swim then leaves it alone; `{}` by the owner is "a side quest", off the list
  whatever a task says);
- or its parent thread is.

A day with no goals, or a freestyle one, has no list (`listed` gives None): Home then shows what waits on the owner,
as before. No model here. Standard library only.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import day, records, store

SWIM = "Swim"  # who linked a thread when the step did
YOU = "you"


def goals(wid: str, now: datetime | None = None) -> dict | None:
    """The list as a workspace sees it, or None when today has none: `tasks`, `{task id: the goal's words}` (today's
    goals here, and this week's tasks here under a goal of the week still open), and `week`, `{goal id: its words}`
    (the week's open goals, every workspace's)."""
    now = day._now(now)
    today = now.date().isoformat()
    r = day.record(now.date())
    if not r or r["fields"].get("freestyle") or not r["fields"]["goals"]:
        return None
    week = {k["id"]: k["text"] for k in day.week_goals(now.date()) if not k.get("done")}
    monday = (now.date() - timedelta(days=now.weekday())).isoformat()
    tasks: dict[str, str] = {}
    for rec in sorted(records.find("zero", "day"), key=lambda x: x["fields"]["date"]):
        d = rec["fields"]["date"]
        if not monday <= d <= today:
            continue
        for g in rec["fields"]["goals"]:
            if g["workspace"] == wid and g.get("task") and (d == today or g.get("goal") in week):
                tasks[g["task"]] = g["text"]
    return {"tasks": tasks, "week": week}


def listed(wid: str, now: datetime | None = None) -> dict[str, str] | None:
    """The workspace's threads on the list, `{thread id: the goal's words}`; None when today has no list."""
    g = goals(wid, now)
    if g is None:
        return None
    tasks, out = g["tasks"], {}
    if tasks:
        loose = set(tasks)
        for rec in records.find(wid, "task"):
            f = rec["fields"]
            under = rec["id"] if rec["id"] in tasks else f["parent"] if f["plan"] and f["parent"] in tasks else ""
            for tid in ((f["thread"], f["origin"]) if under == rec["id"] else (f["thread"],) if under else ()):
                if tid:
                    out.setdefault(tid, tasks[under])
                    loose.discard(under)
        for task in loose:  # a task that names no thread: the threads one hop from it in the links
            for tid in day.thread_ids(wid, task):
                out.setdefault(tid, tasks[task])
    heads = store.thread_heads(wid, shared=True)  # only read
    off = set()
    for h in heads:
        link = h.get("goal")
        if link is None:
            continue
        if link.get("task") in tasks:
            out[h["id"]] = tasks[link["task"]]
        elif link.get("week") in g["week"]:
            out[h["id"]] = g["week"][link["week"]]
        elif not link and h.get("goal_by") == YOU:  # the owner said: a side quest
            out.pop(h["id"], None)
            off.add(h["id"])
    by = {h["id"]: h for h in heads}
    for h in heads:  # a sub-thread follows the thread it works for
        if h["id"] in out or h["id"] in off:
            continue
        p, seen = h.get("parent"), set()
        while p and p not in seen:
            seen.add(p)
            if p in out:
                out[h["id"]] = out[p]
                break
            p = (by.get(p) or {}).get("parent")
    return out


def options(wid: str, now: datetime | None = None) -> list[dict]:
    """The goals a thread of this workspace may be for: today's here that are not done, then the week's open ones
    that name this workspace or none. Each `{"task": id, "text"}` or `{"week": id, "text"}`. None when no list."""
    now = day._now(now)
    g = goals(wid, now)
    if g is None:
        return []
    r = day.record(now.date())
    out = [{"task": x["task"], "text": x["text"]} for x in r["fields"]["goals"]
           if x["workspace"] == wid and x.get("task") and not x.get("done")]
    names = day._ws_names()
    out += [{"week": gid, "text": text} for gid, text in g["week"].items() if day._week_ws(text, names) in (wid, "")]
    return out


def of(wid: str, t: dict, now: datetime | None = None) -> dict | None:
    """What a thread's page says of its goal: `text` (the goal it is for, or ""), `by` (who said so: Swim, you, or ""
    when a task ties it), `link` (the thread's own), `options` to pick from. None when today has no list."""
    on = listed(wid, now)
    if on is None:
        return None
    return {"text": on.get(t["id"], ""), "by": t.get("goal_by", "") if t.get("goal") is not None else "",
            "link": t.get("goal"), "options": options(wid, now)}


def link(wid: str, tid: str, goal: dict | None, by: str, now: datetime | None = None) -> dict:
    """Say which goal a thread is for: one of `options`, `{}` (none: a side quest), or None (nothing said: back to
    what its tasks say, and Swim may link it again). Raises ValueError for a goal that is not on the list."""
    if goal:
        goal = {k: goal[k] for k in ("task", "week") if goal.get(k)}
        if len(goal) != 1 or not any(all(o.get(k) == v for k, v in goal.items()) for o in options(wid, now)):
            raise ValueError("that goal is not on today's list nor the week's")
    return store.update_thread(wid, tid, goal=goal, goal_by=by if goal is not None else "")


# ------------------------------------------------------------------- the step's part (titles.py)

def offer(wid: str, t: dict, now: datetime | None = None) -> list[dict]:
    """The goals the naming step may link a thread to: none when the owner said which, when it is a sub-thread (it
    follows its parent), or when a task of the list already names it."""
    if t.get("goal_by") == YOU or t.get("parent") or t.get("hidden"):
        return []
    on = listed(wid, now)
    if on is None or (t["id"] in on and not t.get("goal")):
        return []
    return options(wid, now)


def lines(opts: list[dict]) -> str:
    return "\n".join(f"{i}. {o['text']}" for i, o in enumerate(opts, 1))


def took(wid: str, tid: str, opts: list[dict], answer) -> dict | None:
    """Keep what the step said: the number of one of `opts`, or 0 for none (a link Swim made before is taken back).
    The owner's word, said meanwhile, stays. Returns the link kept, or None."""
    try:
        n = int(str(answer).strip().split()[0].strip("."))
    except (ValueError, IndexError):
        return None
    with store.lock:
        t = store.get_thread(wid, tid)
        if t.get("goal_by") == YOU:
            return None
        if not 1 <= n <= len(opts):
            if t.get("goal") is not None:
                store.update_thread(wid, tid, goal=None, goal_by="")
            return None
        goal = {k: v for k, v in opts[n - 1].items() if k != "text"}
        if t.get("goal") != goal:
            store.update_thread(wid, tid, goal=goal, goal_by=SWIM)
        return goal
