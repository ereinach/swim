"""Tidy: each night, find the threads that look finished and offer to archive them.

A thread is looked at when it rests: no agent working on it, nothing waiting on the owner, the last
word the agent's, untouched for a while (IDLE), and not looked at since its last message. One step
reads it (the same reading History compresses) and says whether its goal looks met. When it does,
the thread gets the agent's own archive suggestion, `suggest_archive`: the thread shows it, and the
threads panel shows an Archive button on the line. The owner archives; Tidy never does.

Runs once a night at HOUR, or as soon as the computer is awake after it. The last run is kept in
`.swim/runs/tidy.json`, out of git.

Tidy also gives back what archived threads hold in git (`release`): the worktree and the branch of a thread whose
work is all merged, when it is archived, and for the ones that could not be then, when Swim starts and each night (`sweep`);
and each night, what the workspace's builds left on its build machine (buildhost.sweep).
"""
from __future__ import annotations

import os
import sys
import threading
from datetime import datetime, timedelta

from . import agent, buildhost, history, permissions, steps, store, terminal

HOUR = 4  # in the night, when nothing else runs
IDLE = 12 * 3600  # seconds a thread rests before it is looked at
MOST = 20  # threads looked at per workspace and night, newest first: each one is a model call


def _last(wid: str) -> str:
    return (store.read_json(store.state_dir(wid) / "runs" / "tidy.json") or {}).get("last", "")


def due(last: str, now: datetime) -> bool:
    """Whether it has not run since the last HOUR o'clock."""
    mark = now.replace(hour=HOUR, minute=0, second=0, microsecond=0)
    if now < mark:
        mark -= timedelta(days=1)
    return not last or datetime.fromisoformat(last) < mark


def resting(t: dict, now: datetime) -> bool:
    """Whether a thread is one to look at: at rest, its last word the agent's, untouched since IDLE."""
    last = t["messages"][-1] if t["messages"] else None
    return bool(last and last["role"] == "agent" and not t["archived"] and not t.get("quick") and not t.get("hidden") and not agent.running(t)
                and not t["needs_you"] and not t.get("later") and not t.get("suggest_archive")
                and not permissions.pending(t) and t.get("tidy") != len(t["messages"])
                and (now - datetime.fromisoformat(t["updated"])).total_seconds() >= IDLE)


def _step():
    import dspy  # takes seconds to import: only when a thread is looked at

    class ThreadIsFinished(dspy.Signature):
        """Say whether a thread of work is finished and can be archived: the goal it was started for
        is met, or was dropped, and nothing is left in it for the agent or the owner to do, answer or
        decide. A thread is not finished when the agent's last message asks something, waits on an
        approval or a decision, or says work is left; nor when its plan has steps not done. Work that
        is done but not merged yet still counts as finished. When in doubt, it is not finished."""
        thread: str = dspy.InputField(desc="the thread: its messages in order, then its plan and the state of its branch")
        finished: bool = dspy.OutputField()
        achieved: str = dspy.OutputField(desc="when finished, one line saying what was achieved, "
                                              "like \"The landing page is built and its form saves sign-ups.\"; otherwise empty")

    return ThreadIsFinished


def judge(ws: dict, discussion: str) -> tuple[bool, str]:
    """One model call: whether the thread is finished, and what it achieved."""
    got = steps.run(_step(), ws, thread=discussion)
    return bool(got.finished), " ".join(str(got.achieved or "").split())


def check(wid: str, now: datetime | None = None) -> int:
    """Look at the workspace's resting threads. Returns how many were found finished."""
    now = now or datetime.now().astimezone()
    ws, found = store.workspace(wid), 0
    for t in [t for t in store.list_threads(wid) if resting(t, now)][:MOST]:
        said = len(t["messages"])
        try:
            done, achieved = judge(ws, history._discussion(wid, t))
        except Exception as exc:  # looked at again the next night
            print(f"Tidy could not read {wid}/{t['id']}: {exc}", file=sys.stderr)
            continue
        with store.lock:
            t = store.get_thread(wid, t["id"])
            if len(t["messages"]) != said or agent.running(t):
                continue  # it moved while it was read
            t["tidy"] = said  # not looked at again until something is said
            if done and achieved:
                t["suggest_archive"] = achieved
                found += 1
            store.save_thread(t)
    store.write_json(store.state_dir(wid) / "runs" / "tidy.json", {"last": now.isoformat(timespec="seconds")})
    if found:
        store.commit(wid, f"Tidy: {found} thread{'s' * (found != 1)} look finished")
    return found


def archived(wid: str, tid: str) -> None:
    """What follows a thread's archiving, whoever archived it (the owner, or Noctambulist after a week, noctambulist.py): its entry in the
    workspace's history, the habits that listen, and its worktree and branch given back once its work is merged (in the
    background: removing a copy of the folder takes a while)."""
    from . import habits  # habits reads records, which agents and the routes import
    history.start(wid, tid)
    habits.happened(wid, "thread.archived", store.get_thread(wid, tid)["title"], tid)
    threading.Thread(target=release, args=(wid, tid), daemon=True).start()
    threading.Thread(target=buildhost.drop, args=(wid, tid), daemon=True).start()  # its copy on the build machine


def release(wid: str, tid: str, terminals: list[dict] | None = None) -> bool:
    """Remove an archived thread's worktree and branch once nothing is lost by it (store.release), unless a terminal
    still runs there. Never fails the caller: what could not be removed is tried again by the next sweep."""
    try:
        if any(x.get("thread") == tid and x["running"] for x in (terminal.listing(wid) if terminals is None else terminals)):
            return False
        if not store.release(wid, tid):
            return False
        parent = store.get_thread(wid, tid).get("parent")
        if parent:  # the thread it merged into may have waited for this one
            release(wid, parent, terminals)
        return True
    except Exception as exc:
        print(f"Tidy could not release {wid}/{tid}: {exc}", file=sys.stderr)
        return False


def sweep(wid: str) -> int:
    """Release every archived thread of the workspace that can be. Returns how many were."""
    held = [t for t in store.list_threads(wid) if t.get("archived") and t.get("branch")]
    terminals = terminal.listing(wid) if held else []
    return sum(release(wid, t["id"], terminals) for t in held)


def _builds(wid: str) -> None:
    """What the workspace's builds left on its build machine and no thread needs, removed (buildhost.sweep)."""
    got = buildhost.sweep(wid)
    if got.get("error"):
        print(f"Build machine of {wid} not cleaned: {got['error']}", file=sys.stderr)
    elif got.get("dropped"):
        print(f"Build machine of {wid}: {len(got['dropped'])} folders removed, {got['freed'] // 1024} MB freed", file=sys.stderr)


def routine(every: int = 600) -> threading.Event | None:
    """Every 10 minutes, check each workspace whose nightly check is due. Off under pytest. Set the event to stop."""
    if "PYTEST_CURRENT_TEST" in os.environ:
        return None
    stop = threading.Event()

    def look() -> None:
        for ws in store.workspaces():  # on starting: what was archived before, or while a terminal ran there
            sweep(ws["id"])
        while not stop.wait(every):
            now = datetime.now().astimezone()
            for ws in store.workspaces():
                try:
                    if due(_last(ws["id"]), now):
                        sweep(ws["id"])
                        _builds(ws["id"])
                        check(ws["id"], now)
                except Exception as exc:  # tried again at the next pass
                    print(f"Tidy of {ws['id']} did not run: {exc}", file=sys.stderr)
                if stop.is_set():
                    return

    threading.Thread(target=look, daemon=True, name="tidy-routine").start()
    return stop
