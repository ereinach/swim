"""Replan: a plan's steps checked at the end of a turn.

An agent often finishes a step and says so in its reply without sending its plan again, so the plan stays
unchecked ("0 of 8" under a reply that says "merged"). When a turn ends with steps still to do and no new
plan in the reply, one step (steps.py) on Haiku reads the steps, the reply and the files the turn changed, in
the background, and names the steps the reply shows were done, each with the words that show it.

It only moves forward: a step to do or in progress becomes done, never the other way, and a blocked step is
left to the owner. Python checks each quote is in the reply (or names a file the turn changed) and drops the
verdict when it is not. What it ticked is kept on the reply (`replan`), drawn under it with an Undo on each
(`web/replan.js`): the owner puts a step back as it was.
"""
from __future__ import annotations

import sys
import threading

from . import records, steps, store

MODEL = "haiku"  # a small job: the quick model, whatever the workspace's
REPLY_MAX = 6000  # characters of the reply the model reads
FILES_MAX = 40  # changed files it is told of
WHO = "Plan check"
OPEN = ("todo", "run")  # the statuses a step may be moved out of

_checking: set[tuple[str, str]] = set()


def _step():
    import dspy  # takes seconds to import: only when a plan is checked

    class ReplyToPlanChecks(dspy.Signature):
        """An agent works through a plan, step by step. Its reply ends a turn without sending the plan again, so
        its steps may be out of date. Name the open steps the reply shows are completely done now: finished by
        this turn, or reported finished in it. A step only started, planned, promised or half done is not done.
        When unsure, leave it out. For each, give the step's number and, after a bar, a short quote copied word
        for word from the reply (or a changed file's path) that shows it: `3 | merged into main`."""
        steps: str = dspy.InputField(desc="the plan, one step a line: its number, its status, its title")
        reply: str = dspy.InputField(desc="the agent's reply")
        changed: str = dspy.InputField(desc="the files the turn changed, or none")
        done: list[str] = dspy.OutputField(desc="one `number | quote` per step that is done; none when nothing is")

    return ReplyToPlanChecks


def _norm(text: str) -> str:
    return " ".join(str(text).lower().replace("`", "").replace("*", "").split())


def judge(ws: dict, plan: list[dict], reply: str, changed: list[str]) -> list[dict]:
    """The open steps of `plan` the reply shows are done: `[{id, title, quote, was}]`. A verdict whose quote
    is not in the reply or the changed files, or that names a step not open, is dropped."""
    todo = {i + 1: k for i, k in enumerate(plan) if k["status"] in OPEN}
    if not todo or not reply.strip():
        return []
    lines = "\n".join(f"{i + 1}. [{k['status']}] {k['title']}" for i, k in enumerate(plan))
    got = steps.run(_step(), ws, MODEL, steps=lines, reply=reply[:REPLY_MAX], changed="\n".join(changed[:FILES_MAX]) or "none")
    where, out, seen = _norm(reply) + "\n" + _norm("\n".join(changed)), [], set()
    for line in got.done:
        num, _, quote = str(line).partition("|")
        try:
            n = int(num.strip().strip("`").rstrip("."))
        except ValueError:
            continue
        quote = " ".join(quote.split()).strip("\"'“”` ")
        if n not in todo or n in seen or len(_norm(quote)) < 3 or _norm(quote) not in where:
            continue
        seen.add(n)
        k = todo[n]
        out.append({"id": k["id"], "title": k["title"], "quote": quote, "was": k["status"]})
    return out


def check(wid: str, tid: str, mid: int) -> list[dict]:
    """Tick what reply `mid` of the thread shows done, and keep it on the reply. What it ticked."""
    t = store.get_thread(wid, tid)
    msg = next(m for m in t["messages"] if m["id"] == mid)
    plan = records.plan(wid, tid)
    plan = [k for k in plan if k.get("id")]
    files = [f["path"] for f in ((msg.get("changed") or {}).get("files") or [])]
    found = judge(store.workspace(wid), plan, msg["text"], files)
    if not found:
        return []
    with store.lock:
        now = {k["id"]: k["status"] for k in records.plan(wid, tid)}
        found = [f for f in found if now.get(f["id"]) in OPEN]  # the plan may have moved meanwhile
        for f in found:
            f["was"] = now[f["id"]]
            records.update(wid, "task", f["id"], {"status": "done"}, WHO, commit=False)
        if not found:
            return []
        t = store.get_thread(wid, tid)
        next(m for m in t["messages"] if m["id"] == mid)["replan"] = found
        store.save_thread(t)
    store.commit(wid, f"Plan of {tid}: {len(found)} step{'s' * (len(found) != 1)} checked ({WHO})")
    return found


def undo(wid: str, tid: str, mid: int, rid: str) -> dict:
    """The owner puts a ticked step back as it was. Raises KeyError when it is not one this check ticked."""
    with store.lock:
        t = store.get_thread(wid, tid)
        msg = next(m for m in t["messages"] if m["id"] == mid)
        item = next(f for f in msg.get("replan") or [] if f["id"] == rid and not f.get("undone"))
        try:
            records.update(wid, "task", rid, {"status": item["was"]}, "you", commit=False)
        except Exception:
            pass  # the step left the plan meanwhile: nothing to put back
        item["undone"] = True
        store.save_thread(t)
    store.commit(wid, f"Plan of {tid}: a step put back ({item['was']})")
    return item


def start(wid: str, tid: str, mid: int) -> bool:
    """Check the plan against reply `mid` in the background. False when no step is open, or it is already on."""
    with store.lock:
        if (wid, tid) in _checking or not any(k["status"] in OPEN for k in records.plan(wid, tid)):
            return False
        _checking.add((wid, tid))

    def run() -> None:
        try:
            check(wid, tid, mid)
        except Exception as exc:  # the plan stays as the agent left it
            print(f"swim: could not check the plan of thread {tid}: {exc}", file=sys.stderr)
        finally:
            _checking.discard((wid, tid))

    threading.Thread(target=run, daemon=True, name=f"replan-{tid}").start()
    return True
