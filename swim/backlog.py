"""What a later block proposes, set against the backlog before the owner sees it.

An item of a later block (blocks.py) either adds a task or amends one already there (`- amend <task id> | what
changes`). Before the card shows, Swim looks for a task of the backlog it repeats, two ways, as for habits:
- at once, without a model: the open tasks whose title shares most of its words (`similar`);
- in the background, one step: the task it is the same as, and the tasks or principles it goes against
  (`warnings`). The card fills in when it is back (`check`: pending, done, unavailable).
The owner then adds it, or amends the task it repeats: the item's note is added to that task's.
"""
from __future__ import annotations

import re
import sys
import threading
from datetime import date

from . import records, store

SHOWN = 80  # open tasks the step reads
SAME = 0.6  # share of the shorter title's words two titles have in common to look alike
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "and", "for", "with", "from", "into", "that", "this", "its", "our", "your", "are", "not", "but",
         "add", "make", "when", "what", "one", "all", "les", "des", "une", "pour", "dans", "avec"}


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _STOP}


def open_tasks(wid: str) -> list[dict]:
    """The backlog's tasks still to do: not a plan's steps, not done."""
    return [r for r in records.find(wid, "task") if not r["fields"]["plan"] and r["fields"]["status"] != "done"]


def similar(title: str, tasks: list[dict]) -> list[dict]:
    """The open tasks whose title looks like this one, closest first."""
    mine, out = _words(title), []
    for r in tasks:
        theirs = _words(r["fields"]["title"])
        if mine and theirs:
            score = len(mine & theirs) / min(len(mine), len(theirs))
            if score >= SAME:
                out.append((score, r))
    return [{"id": r["id"], "title": r["fields"]["title"]} for _, r in sorted(out, key=lambda x: -x[0])[:3]]


def review(wid: str, items: list[dict]) -> list[dict]:
    """Each item as the card shows it: the task it amends, or those it looks like, and its check to come."""
    tasks = open_tasks(wid)
    by_id = {r["id"]: r for r in records.find(wid, "task")}
    for it in items:
        it["warnings"] = []
        if it.get("amend"):
            r = by_id.get(it["amend"])
            if r is None or r["fields"]["plan"]:
                it["warnings"].append(f"There is no task {it['amend']} in the backlog: it would be added as a new one.")
                it.pop("amend")
            else:
                it["amend"] = {"id": r["id"], "title": r["fields"]["title"]}
                it["title"] = it["title"] or r["fields"]["title"]
        if not it.get("amend"):
            it["similar"] = similar(it["title"], tasks)
        it["check"] = "pending" if tasks else "done"
    return items


def against(ws: dict, item: dict, backlog: str, principles: str) -> tuple[str, list[str]]:
    """One model call: the task of the backlog the item is the same as (its id, or ""), and what it goes against."""
    from . import steps
    import dspy

    class LaterAgainstBacklog(dspy.Signature):
        """An agent proposes something to do later, for the owner's backlog. Before it is added, read it against the
        backlog's open tasks and the workspace's principles. Name the task it is the same as, or would only add a
        detail to: same outcome, even in other words. And report real contradictions only: a task it would undo or
        fight, a principle it breaks. No style remarks, no loose links. One short plain sentence each."""
        proposal: str = dspy.InputField(desc="the proposed task: its title, then what it is and why")
        backlog: str = dspy.InputField(desc="the open tasks, one per line: id, title, note")
        principles: str = dspy.InputField(desc="the workspace's principles, or none")
        same_as: str = dspy.OutputField(desc="the id of the open task it is the same as, or none")
        conflicts: list[str] = dspy.OutputField(desc="each task or principle it goes against, and how; none when nothing")

    got = steps.run(LaterAgainstBacklog, ws, proposal=f"{item['title']}\n{item.get('note', '')}".strip(),
                    backlog=backlog, principles=principles or "none")
    same = str(got.same_as).strip().strip("`")
    return same, [" ".join(str(x).split()) for x in got.conflicts if str(x).strip() and str(x).strip().lower() != "none"]


def check_later(wid: str, tid: str, mid: int) -> None:
    """Set a reply's later items against the backlog, in the background. The card shows it when it is back."""
    threading.Thread(target=_check, args=(wid, tid, mid), daemon=True, name="later-check").start()


def _items(t: dict, mid: int) -> list[dict]:
    return next(m for m in t["messages"] if m["id"] == mid).get("later") or []


def _check(wid: str, tid: str, mid: int) -> None:
    try:
        n = len(_items(store.get_thread(wid, tid), mid))
        ws, principles = store.workspace(wid), store.read_doctrine(wid).strip()
        tasks = {r["id"]: r for r in open_tasks(wid)}
    except (KeyError, StopIteration):
        return
    backlog = "\n".join(f"- {r['id']}: {r['fields']['title']}" + (f" ({' '.join(r['fields']['note'].split())[:200]})" if r["fields"]["note"] else "")
                        for r in list(tasks.values())[-SHOWN:])
    for k in range(n):
        it = _items(store.get_thread(wid, tid), mid)[k]
        if it.get("check") != "pending":
            continue
        try:
            same, found = against(ws, it, backlog, principles) if backlog else ("", [])
        except Exception as exc:
            print(f"A later item of {wid} was not checked against the backlog: {exc}", file=sys.stderr)
            same, found = "", None
        with store.lock:
            try:
                t = store.get_thread(wid, tid)
                it = _items(t, mid)[k]
            except (KeyError, StopIteration, IndexError):
                return
            it["check"] = "unavailable" if found is None else "done"
            it["warnings"] = [*it.get("warnings", []), *(found or [])]
            if same in tasks and not it.get("amend") and same not in {s["id"] for s in it.get("similar", [])}:
                it["similar"] = [{"id": same, "title": tasks[same]["fields"]["title"]}, *it.get("similar", [])][:3]
            store.save_thread(t)


def amend(wid: str, rid: str, item: dict, thread_title: str) -> dict:
    """Add what a later item says to a task already in the backlog: a dated line at the end of its note."""
    r = records.get(wid, "task", rid)
    what = " ".join(x for x in (item["title"] if item["title"] != r["fields"]["title"] else "", item.get("note", "")) if x)
    line = f"{date.today().isoformat()}, from “{thread_title}”: {what or 'came up again'}"
    note = r["fields"]["note"].rstrip()
    return records.update(wid, "task", rid, {"note": f"{note}\n\n{line}" if note else line}, by="you", commit=False)
