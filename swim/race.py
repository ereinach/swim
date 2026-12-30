"""Races: the same brief to several agents at once, each on its own branch; the owner merges the best (`!!race`).

After karpathy/autoresearch's spawn.sh, which starts one agent per GPU on the same program. Here:
1. `!!race opus sonnet codex <brief>` (models, or `codex` for Codex) or `!!race 3` (three on the thread's own model).
   Nothing starts: the thread holds the brief and Swim puts a card to the owner with what it may cost (`estimate`: what
   a thread and a turn of this workspace cost lately, times the entrants, beside what is left of the windows).
2. Go ahead (`go`, the owner's only) starts one background sub-thread per entrant (`racer` on it: the race's thread, its
   label; `runs_on` when it is Codex's), all from this thread's branch. They never merge themselves (the merge route
   refuses an agent there). With `!!experiment` too, each runs as an experiment (experiment.py), from the measure the
   owner gave or proposing its own.
3. `standing` says how each goes, worked out when asked (state, commits and lines changed against this branch, its last
   checks, its best score, what it cost). Once none is at work (`ended`, from agent._finish), the race thread asks the
   owner to pick: the pick is merged here (`pick`), the others archived without merging.

    thread["race"]   {"state": asked|running|ended|picked|dropped, "brief", "entrants": [{"label", "model", "runner", "thread"}],
                      "estimate", "experiment": {"budget", "cfg"} or None, "winner"}

Standard library only.
"""
from __future__ import annotations

import re
import statistics
import subprocess

from . import store

MOST = 6  # entrants at most
MODELS = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5", "fable": "claude-fable-5-2"}
WORD = re.compile(r"^\s*([A-Za-z]+|\d)\b[ \t,]*")
SAMPLE = 40  # the recent threads the estimate reads


def entrants(text: str, model: str = "") -> tuple[str, list[dict]]:
    """The brief without its entrants, and the entrants: the leading words that name a model, Codex, or a count."""
    out: list[dict] = []
    while True:
        m = WORD.match(text)
        if not m:
            break
        w = m.group(1).lower()
        if w.isdigit() and not out:
            out = [{"label": f"{i + 1}", "model": model, "runner": ""} for i in range(int(w))]
        elif w in MODELS:
            out.append({"label": w, "model": MODELS[w], "runner": "claude"})
        elif w == "codex":
            out.append({"label": "codex", "model": "", "runner": "codex"})
        elif w == "claude":
            out.append({"label": "claude", "model": model, "runner": "claude"})
        else:
            break
        text = text[m.end():]
    for e, n in zip(out, _labels([e["label"] for e in out])):
        e["label"] = n
    return text.strip(), out


def _labels(names: list[str]) -> list[str]:
    """Each name once: the second opus is opus 2."""
    seen: dict[str, int] = {}
    out = []
    for n in names:
        seen[n] = seen.get(n, 0) + 1
        out.append(n if names.count(n) == 1 else f"{n} {seen[n]}")
    return out


def check(found: list[dict]) -> None:
    if len(found) < 2:
        raise ValueError("A race needs two entrants at least: `!!race 3 …`, or models, `!!race opus codex …`.")
    if len(found) > MOST:
        raise ValueError(f"A race takes {MOST} entrants at most.")


def estimate(wid: str, n: int, usage: dict | None = None) -> dict:
    """What a race of `n` may cost, from what this workspace's threads cost lately (`cost` and `turns` on a thread,
    counted by agent.py), and what is left of the subscription's windows."""
    from . import budget, onward
    from . import usage as use
    rows = [t for t in store.thread_heads(wid) if t.get("turns")]
    rows = sorted(rows, key=lambda t: t.get("updated") or "", reverse=True)[:SAMPLE]
    each = statistics.median([float(t.get("cost") or 0) for t in rows]) if rows else None
    turn = statistics.median([float(t.get("cost") or 0) / max(1, int(t["turns"])) for t in rows]) if rows else None
    most = onward.most() or onward.MOST
    left = budget.left(use.usage() if usage is None else usage)
    return {"n": n, "threads": len(rows), "each": _r(each), "turn": _r(turn), "most": most,
            "low": _r(each * n) if each is not None else None, "high": _r(turn * most * n) if turn is not None else None,
            "left": {k: round(v * 100) for k, v in left.items()}}


def _r(v):
    return None if v is None else round(v, 2)


def ask(t: dict, brief: str, found: list[dict], exp: dict | None, est: dict) -> dict:
    """Hold the race for the owner's go-ahead (the thread is saved by the caller)."""
    t["race"] = {"state": "asked", "brief": brief, "entrants": found, "estimate": est, "experiment": exp, "asked": store.now()}
    t["needs_you"], t["why"], t["unread"] = True, "waiting", True
    return t["race"]


def go(wid: str, tid: str, port: int) -> dict:
    """The owner's Go ahead: one background sub-thread per entrant, each started."""
    from . import agent, experiment
    with store.lock:
        t = store.get_thread(wid, tid)
        r = t.get("race") or {}
        if r.get("state") != "asked":
            raise ValueError("no race waits for a go-ahead here")
        r["state"], r["started"] = "running", store.now()
        t["needs_you"], t["why"] = False, ""
        store.save_thread(t)
    for e in r["entrants"]:
        sub = store.create_thread(wid, r["brief"], tid, [], e.get("model") or "", t.get("effort") or "",
                                  agent_id=t.get("agent_id") or "", background=True)
        exp = r.get("experiment")
        with store.lock:
            s = store.get_thread(wid, sub["id"])
            s["racer"] = {"race": tid, "label": e["label"], "of": len(r["entrants"])}
            if e.get("runner"):
                s["runs_on"] = e["runner"]
            s["title"] = f"{t['title']} · {e['label']}"
            s["named"] = True
            if exp:
                experiment.begin(s, r["brief"], exp.get("budget"), exp.get("cfg"))
                s["messages"][-1]["commands"] = ["experiment"]
            store.save_thread(s)
        e["thread"] = sub["id"]
        if exp and exp.get("cfg"):
            experiment.start(wid, sub["id"], port)
        else:
            agent.start_soon(wid, sub["id"], port)
    with store.lock:
        t = store.get_thread(wid, tid)
        t["race"]["entrants"] = r["entrants"]
        store.save_thread(t)
    return t


def drop(wid: str, tid: str) -> dict:
    with store.lock:
        t = store.get_thread(wid, tid)
        if (t.get("race") or {}).get("state") != "asked":
            raise ValueError("no race waits here")
        t["race"]["state"] = "dropped"
        t["needs_you"], t["why"] = False, ""
        store.save_thread(t)
        return t


def _git(wid: str, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=store.workspace(wid)["path"], capture_output=True, text=True,
                              timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _at_rest(s: dict) -> bool:
    from . import agent
    e = s.get("experiment") or {}
    return (not agent.running(s) and not any(m.get("pending") for m in s["messages"]) and not s.get("queued")
            and not s.get("later") and not e.get("measuring") and e.get("state") not in ("running", "baseline"))


def standing(wid: str, tid: str) -> dict:
    """How each entrant goes, worked out now."""
    from . import agent
    t = store.get_thread(wid, tid)
    r = dict(t.get("race") or {})
    rows = []
    for e in r.get("entrants") or []:
        if not e.get("thread"):
            rows.append({**e, "state": "not started"})
            continue
        try:
            s = store.get_thread(wid, e["thread"])
        except KeyError:
            rows.append({**e, "state": "gone"})
            continue
        last = next((m for m in reversed(s["messages"]) if m["role"] == "agent"), None)
        checks = (last or {}).get("checks") or []
        x = s.get("experiment") or {}
        diff = _git(wid, "diff", "--shortstat", f"{t.get('branch')}...{s.get('branch')}") if t.get("branch") and s.get("branch") else ""
        ahead = _git(wid, "rev-list", "--count", f"{t.get('branch')}..{s.get('branch')}") if t.get("branch") and s.get("branch") else ""
        state = ("working" if agent.running(s) or not _at_rest(s) else "needs you" if s.get("needs_you") and s.get("why") not in ("", "reply")
                 else "archived" if s.get("archived") else "done")
        rows.append({**e, "state": state, "title": s["title"], "why": s.get("why", ""), "diff": diff,
                     "commits": int(ahead) if ahead.isdigit() else 0, "cost": s.get("cost"), "turns": s.get("turns"),
                     "checks": {"ok": sum(1 for c in checks if c.get("ok")), "failed": sum(1 for c in checks if not c.get("ok"))},
                     "said": ((last or {}).get("text") or "").strip().split("\n")[0][:240],
                     "best": x.get("best"), "base": x.get("base"), "better": x.get("better"), "tries": len(x.get("tries") or [])})
    return {**r, "rows": rows}


def ended(wid: str, sub: dict) -> None:
    """A racer's turn ended: once none of them is at work, the race thread asks the owner to pick."""
    tid = (sub.get("racer") or {}).get("race")
    if not tid:
        return
    try:
        t = store.get_thread(wid, tid)
    except KeyError:
        return
    r = t.get("race") or {}
    if r.get("state") != "running":
        return
    subs = []
    for e in r.get("entrants") or []:
        try:
            subs.append(store.get_thread(wid, e["thread"]))
        except (KeyError, TypeError):
            continue
    if any(not _at_rest(s) for s in subs):
        return
    with store.lock:
        t = store.get_thread(wid, tid)
        t["race"]["state"], t["race"]["ended"] = "ended", store.now()
        t["needs_you"], t["why"], t["unread"] = True, "waiting", True
        store.save_thread(t)


def pick(wid: str, tid: str, winner: str) -> dict:
    """Merge the winner into the race's thread, and archive every entrant (the others without merging)."""
    from . import habits, tidy
    t = store.get_thread(wid, tid)
    r = t.get("race") or {}
    ids = [e.get("thread") for e in r.get("entrants") or []]
    if r.get("state") not in ("running", "ended") or winner not in ids:
        raise ValueError("pick one of this race's threads")
    store.merge(wid, winner)  # a conflict raises and changes nothing
    habits.happened(wid, "thread.merged", store.get_thread(wid, winner)["title"], winner)
    for sid in ids:
        try:
            if not store.get_thread(wid, sid)["archived"]:
                store.update_thread(wid, sid, archived=True)
                tidy.archived(wid, sid)
        except KeyError:
            continue
    with store.lock:
        t = store.get_thread(wid, tid)
        t["race"].update(state="picked", winner=winner, picked=store.now())
        t["needs_you"], t["why"] = False, ""
        store.save_thread(t)
        return t


# ------------------------------------------------------------------ what the agent is told

def prompt(t: dict | None) -> str:
    me = (t or {}).get("racer")
    if not me:
        return ""
    return f"""
## This thread is one entrant of a race (the owner's !!race)
{me['of']} agents were given the same brief, each in a thread and on a branch of its own; you are "{me['label']}". Work it
through on your own, as well as you can, and keep to the brief: the owner compares the branches and merges the best one.
Never merge your branch and never post to the thread the race comes from: Swim refuses both. Do not look at the other
entrants' branches. When you are done, end with an archive block that says in one line what you achieved; ask the owner
only what you truly cannot settle alone.
"""
