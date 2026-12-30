"""Experiments: a thread that keeps or reverts its work by a number (the owner's `!!experiment`).

After karpathy/autoresearch's program.md: each turn the agent makes one change, Swim measures it with a command that
prints a number, keeps the commit when the number got better and resets the branch to the best commit when it did not,
and starts the next turn by itself. Swim is the judge, never the agent: the command runs after the turn, in the thread's
worktree, and its last number is the score.

1. `!!experiment <goal>` (with a number first, `!!experiment 40 …`, the most tries; else onward's limit). With no
   command given, the agent's first turn changes nothing: it proposes the measure in an `experiment` block (`parse`):
       ```experiment
       cmd: uv run python scripts/bench.py | tail -1
       better: lower
       timeout: 10
       expect: about 72 ms
       ```
   drawn as a card the owner edits and Starts once (`routes/experiment.py`). A line `cmd: <command> | lower` in the
   owner's message is the measure given: no proposal, the baseline is measured at once (`given`).
2. Start measures the baseline (`start`), then each turn that ends well is judged (`after`, from agent._finish): kept,
   or the worktree reset to the best commit (`git reset --hard`). A try that prints no number, fails or runs past its
   timeout is a crash, reset too.
3. It ends after `budget` tries, after `PATIENCE` tries in a row with no gain, or by Stop. A card for the owner, an
   error, the agent's archive block or a message of the owner's pauses it (Resume on the card).

    thread["experiment"]  {"goal", "budget", "state": proposing|baseline|running|paused|done, "cmd", "better",
                           "timeout" (minutes), "pattern", "base", "best", "best_sha", "since" (tries with no gain),
                           "tries": [{"n", "score", "kept", "crash", "sha", "at", "what", "out"}], "why", "measuring"}

Its turns are onward's (an `onward` message signed Swim): they wait in the line and for the reserve (waitline.py,
budget.py). Standard library only.
"""
from __future__ import annotations

import re
import subprocess
import threading
import time

from . import confine, store

PATIENCE = 5  # tries in a row with no gain, then it ends
TIMEOUT = 30  # minutes one measure may take, unless the block says
OUT = 1200  # characters of a measure's output kept
BLOCK = re.compile(r"^```experiment[^\n]*\n(.*?)^```[ \t]*$\n?", re.S | re.M)
GIVEN = re.compile(r"(?i)(?<!\S)cmd:[ \t]*(.+?)[ \t]*\|[ \t]*(lower|higher)\b")
NUMBER = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
BUDGET = re.compile(r"^\s*(\d{1,3})\b\s*")
STATES = ("proposing", "baseline", "running", "paused", "done")


def _most() -> int:
    from . import onward
    return onward.most() or onward.MOST


def parse(body: str) -> tuple[str, dict | None]:
    """The reply without its `experiment` block, and the measure it proposes, or None. A block with no `cmd:` is left."""
    m = BLOCK.search(body)
    if not m:
        return body, None
    f = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        if v and k.strip().lower() in ("cmd", "better", "timeout", "expect", "pattern"):
            f[k.strip().lower()] = v.strip()
    if not f.get("cmd"):
        return body, None
    better = "higher" if f.get("better", "").lower().startswith(("high", "more", "max", "up")) else "lower"
    out = {"cmd": f["cmd"], "better": better, "timeout": _minutes(f.get("timeout")), "expect": f.get("expect", ""),
           "pattern": f.get("pattern", "")}
    return (body[:m.start()] + body[m.end():]).strip(), out


def _minutes(v) -> int:
    try:
        return max(1, min(360, int(float(str(v).split()[0]))))
    except (TypeError, ValueError, IndexError):
        return TIMEOUT


def given(text: str) -> tuple[str, int | None, dict | None]:
    """What the owner's `!!experiment` message says: the goal, the most tries (a number first) and the measure when a
    line `cmd: … | lower` gives it."""
    budget = None
    b = BUDGET.match(text)
    if b:
        budget, text = max(1, min(200, int(b.group(1)))), text[b.end():]
    cfg = None
    g = GIVEN.search(text)
    if g:
        cfg = {"cmd": g.group(1), "better": g.group(2).lower(), "timeout": TIMEOUT, "expect": "", "pattern": ""}
        text = (text[:g.start()] + text[g.end():]).strip()
    return text.strip(), budget, cfg


def begin(t: dict, goal: str, budget: int | None, cfg: dict | None) -> dict:
    """Set the experiment on the thread (saved by the caller): proposing, or with its measure when the owner gave it."""
    t["experiment"] = {"goal": goal[:600], "budget": budget or _most(), "state": "proposing", "tries": [], "since": 0,
                       "started": store.now()}
    if cfg:
        t["experiment"].update(cfg, state="baseline")
    return t["experiment"]


def score(out: str, pattern: str = "") -> float | None:
    """The number a measure printed: the pattern's first group (or whole match) at its last match, else the last number."""
    if pattern:
        try:
            hits = list(re.finditer(pattern, out, re.M))
        except re.error:
            hits = []
        if hits:
            h = hits[-1]
            n = NUMBER.search(h.group(1) if h.groups() else h.group(0))
            return float(n.group(0)) if n else None
        return None
    nums = NUMBER.findall(out)
    return float(nums[-1]) if nums else None


def measure(wid: str, t: dict, e: dict) -> dict:
    """Run the measure in the thread's worktree. {"score": a number or None, "ok", "out": the end of what it printed}."""
    cwd = store.thread_dir(wid, t)
    try:
        p = subprocess.run(confine.wrap(["bash", "-c", e["cmd"]], f"{wid}/{t['id']} experiment"), cwd=cwd,
                           capture_output=True, text=True, timeout=int(e.get("timeout") or TIMEOUT) * 60)
    except subprocess.TimeoutExpired:
        return {"score": None, "ok": False, "out": f"Stopped after {e.get('timeout') or TIMEOUT} minutes."}
    except OSError as exc:
        return {"score": None, "ok": False, "out": str(exc)}
    out = (p.stdout or "").strip()
    n = score(out, e.get("pattern", "")) if out else None
    if n is None:
        n = score((p.stderr or "").strip(), e.get("pattern", ""))
    tail = (out + ("\n" + p.stderr.strip() if p.stderr and p.stderr.strip() else ""))[-OUT:]
    return {"score": n if p.returncode == 0 else None, "ok": p.returncode == 0 and n is not None, "out": tail}


def gained(e: dict, n: float | None) -> bool:
    if n is None or e.get("best") is None:
        return False
    return n > e["best"] if e.get("better") == "higher" else n < e["best"]


def mine(m: dict) -> bool:
    """A message the loop sent, or the owner's !!experiment that started it: a turn answering only these is the loop's."""
    return bool((m.get("onward") or {}).get("experiment") is not None) or "experiment" in (m.get("commands") or [])


# ------------------------------------------------------------------ the loop

START = ("(From Swim: the experiment starts. The measure `{cmd}` gives {base} now, the baseline; {better} is better. Make "
         "your first change toward the goal. Swim measures it after your turn: better, it is kept; not, your branch is reset "
         "to the best commit. {left} tries.)")
NEXT = ("(From Swim: try {n} gave {score}, {verdict}. Best so far: {best} (baseline {base}). {reset}Make the next change: "
        "{left} tries left, and it ends after {patience} in a row with no gain.)")


def _say(wid: str, tid: str, text: str, mark: dict, port: int) -> None:
    from . import agent
    store.add_message(wid, tid, "Swim", "user", text, pending=True, extra={"onward": mark})
    agent.start(wid, tid, port)


def _set(wid: str, tid: str, **fields) -> dict:
    with store.lock:
        t = store.get_thread(wid, tid)
        e = t.get("experiment") or {}
        e.update(fields)
        for k in [k for k, v in fields.items() if v is None]:
            e.pop(k, None)
        t["experiment"] = e
        store.save_thread(t)
        return t


def start(wid: str, tid: str, port: int, cfg: dict | None = None, wait: bool = False) -> dict:
    """Measure the baseline, then start the first turn (in the background unless `wait`). `cfg` is the measure the owner
    started from the card, as edited."""
    with store.lock:
        t = store.get_thread(wid, tid)
        e = t.get("experiment")
        if not e:
            raise ValueError("this thread is not an experiment")
        if e["state"] in ("baseline", "running") and e.get("measuring"):
            raise ValueError("Swim is measuring already")
        if cfg:
            e.update({k: cfg[k] for k in ("cmd", "better", "timeout", "pattern") if k in cfg})
            e["timeout"] = _minutes(e.get("timeout"))
        if not e.get("cmd"):
            raise ValueError("no measuring command yet")
        e.update(state="baseline", measuring=store.now(), why="")
        e.pop("out", None)
        store.save_thread(t)
    run = threading.Thread(target=_baseline, args=(wid, tid, port), daemon=True, name="experiment-baseline")
    run.start()
    if wait:
        run.join()
    return store.get_thread(wid, tid)


def _baseline(wid: str, tid: str, port: int) -> None:
    t = store.get_thread(wid, tid)
    e = t["experiment"]
    r = measure(wid, t, e)
    if not r["ok"]:
        _set(wid, tid, state="proposing", measuring=None, out=r["out"],
             why="The measure gave no number: change it and Start again.")
        store.update_thread(wid, tid, needs_you=True, why="waiting", unread=True)
        _told(wid, tid)
        return
    sha = store.head(wid, t)
    t = _set(wid, tid, state="running", measuring=None, base=r["score"], best=r["score"], best_sha=sha, since=0, tries=[])
    e = t["experiment"]
    _say(wid, tid, START.format(cmd=e["cmd"], base=_num(e["base"]), better=e["better"], left=e["budget"]),
         {"n": 0, "of": e["budget"], "experiment": {"base": e["base"]}}, port)


def _num(n) -> str:
    return "no number" if n is None else f"{n:.6g}"


def after(wid: str, t: dict, sent: list[dict], stopped: str, port: int) -> bool:
    """A turn of an experiment thread ended (agent._finish, after its commit). Judge it in the background, or pause the
    loop with why. Whether the experiment took the turn over (onward then does nothing)."""
    e = t.get("experiment") or {}
    if e.get("state") != "running":
        return False
    if stopped:
        _set(wid, t["id"], state="paused", why=stopped)
        return True
    if not all(mine(m) for m in sent):
        _set(wid, t["id"], state="paused", why="You wrote in the thread: the loop waits for you. Resume when you are done.")
        return True
    _set(wid, t["id"], measuring=store.now())
    threading.Thread(target=judge, args=(wid, t["id"], port), daemon=True, name="experiment-judge").start()
    return True


def judge(wid: str, tid: str, port: int) -> dict:
    """Measure the turn's work, keep it or reset to the best, and start the next turn or end."""
    from . import agent
    t = store.get_thread(wid, tid)
    e = t["experiment"]
    r = measure(wid, t, e)
    t = store.get_thread(wid, tid)
    e = t["experiment"]
    if agent.running(t) or e.get("state") != "running":  # the owner came in meanwhile: nothing is reset under them
        return _set(wid, tid, measuring=None, state="paused" if e.get("state") == "running" else e.get("state"),
                    why=e.get("why") or "You wrote in the thread while Swim measured: this try was not judged.")
    sha = store.head(wid, t)
    kept = gained(e, r["score"])
    said = next((m["text"] for m in reversed(t["messages"]) if m["role"] == "agent"), "")
    tri = {"n": len(e.get("tries") or []) + 1, "score": r["score"], "kept": kept, "crash": not r["ok"], "sha": sha,
           "at": store.now(), "what": said.strip().split("\n")[0][:200], **({"out": r["out"]} if not r["ok"] else {})}
    reset = ""
    if not kept and e.get("best_sha") and sha != e["best_sha"]:
        store._hgit(store.thread_dir(wid, t), "reset", "-q", "--hard", e["best_sha"])
        reset = f"Your branch is back at the best commit, {e['best_sha'][:7]}: what you tried is gone from the files (still in git as {(sha or '')[:7]}). "
    fields = {"tries": [*(e.get("tries") or []), tri],
              "since": 0 if kept else int(e.get("since") or 0) + 1}
    if kept:
        fields.update(best=r["score"], best_sha=sha)
    t = _set(wid, tid, **fields)
    e = t["experiment"]
    left = e["budget"] - len(e["tries"])
    if left <= 0 or e["since"] >= PATIENCE:
        why = (f"Ended after its {e['budget']} tries." if left <= 0 else f"Ended after {PATIENCE} tries in a row with no gain.")
        _set(wid, tid, state="done", why=why, ended=store.now(), measuring=None)
        store.update_thread(wid, tid, needs_you=True, why="reply", unread=True)
        _told(wid, tid)
        return store.get_thread(wid, tid)
    verdict = "kept" if kept else ("a crash" if tri["crash"] else "no better")
    _say(wid, tid, NEXT.format(n=tri["n"], score=_num(r["score"]), verdict=verdict, best=_num(e["best"]), base=_num(e["base"]),
                               reset=reset + (f"What it printed ended with:\n{r['out'][-400:]}\n" if tri["crash"] else ""),
                               left=left, patience=PATIENCE),
         {"n": tri["n"], "of": e["budget"], "experiment": {"score": r["score"], "kept": kept, "crash": tri["crash"], "best": e["best"]}}, port)
    return _set(wid, tid, measuring=None)  # only now: until the next turn is asked for, the loop is not at rest (race.py)


def _told(wid: str, tid: str) -> None:
    """The loop came to rest with no turn ending: a race it runs in may be over (race.py)."""
    from . import race
    try:
        race.ended(wid, store.get_thread(wid, tid))
    except Exception:
        pass


def stop(wid: str, tid: str) -> dict:
    t = _set(wid, tid, state="done", why="Stopped by you.", ended=store.now())
    _told(wid, tid)
    return t


def resume(wid: str, tid: str, port: int) -> dict:
    from . import agent
    t = store.get_thread(wid, tid)
    e = t.get("experiment") or {}
    if e.get("state") not in ("paused", "done") or e.get("base") is None:
        raise ValueError("nothing to resume")
    if agent.running(t):
        raise ValueError("the agent is at work: resume once it is done")
    if e["state"] == "done" and len(e.get("tries") or []) >= e["budget"]:
        e["budget"] += max(5, e["budget"] // 2)  # resumed past its end: a few more tries
    t = _set(wid, tid, state="running", why="", since=0, budget=e["budget"])
    e = t["experiment"]
    # the files as they are now become the base to beat from: the owner may have changed them
    _set(wid, tid, best_sha=store.head(wid, t))
    _say(wid, tid, (f"(From Swim: the experiment resumes. Best so far: {_num(e['best'])} (baseline {_num(e['base'])}). "
                    f"Make the next change: {e['budget'] - len(e['tries'])} tries left.)"),
         {"n": len(e["tries"]), "of": e["budget"], "experiment": {"resumed": True}}, port)
    return store.get_thread(wid, tid)


# ------------------------------------------------------------------ what the agent is told

def prompt(t: dict | None) -> str:
    e = (t or {}).get("experiment") or {}
    s = e.get("state")
    if not s:
        return ""
    head = f"\n## This thread is an experiment (the owner's !!experiment)\nThe goal: {e.get('goal') or 'as the owner said in the thread'}\n"
    if s == "proposing":
        return head + """Swim measures your work after each of your turns with one command, keeps the commit when the number gets
better and resets the branch to the best commit when it does not. First, the measure, and nothing else: in this turn change
no file of the project. Read what you need, then propose it in an experiment block, which the owner edits and starts once:
```experiment
cmd: <a shell command run from the thread's folder; its last number printed is the score, so end it with `| tail -1` or a grep when it prints more>
better: lower (or higher)
timeout: <minutes one run may take, 30 at most unless it truly needs more>
expect: <what you think it gives now>
```
A fast, steady measure is worth more than a precise slow one: runs that vary by more than the gains you hope for make the
loop keep noise. When no such command exists yet, write a small script for it in your proposal's text and say so: you add it
in the first turn of the loop (it is then part of what is measured).
"""
    tries = e.get("tries") or []
    stand = (f"The measure: `{e.get('cmd')}`, {e.get('better')} is better. Baseline {_num(e.get('base'))}, best {_num(e.get('best'))}, "
             f"{len(tries)} of {e.get('budget')} tries done.\n")
    if s in ("baseline", "running"):
        return head + stand + f"""Each turn: one change toward the goal, small enough that its score says what it did; say in your first
line what you tried and why. Swim commits it and measures it after your turn: better, kept; not, your branch is reset to the
best commit, so start the next try from the files as they are then. You may run the measure to see that it does not crash,
but its score is Swim's to take. Simpler is better: a tiny gain that adds complexity is not worth it, and removing code for
an equal score is a gain. No plan block, no checks block needed, never merge: the owner does when it ends. A card for the
owner pauses the loop: ask one only when you truly cannot go on. Never edit the measure itself to make the number better.
"""
    return head + stand + f"The loop is {s}: {e.get('why') or ''} Do what the owner asks; Swim does not measure turns now.\n"
