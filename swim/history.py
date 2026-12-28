"""History: what a workspace's threads decided and did, kept as a changelog.

    .swim/history/<thread id>.md    one entry, written when the thread is archived
    .swim/history/digests/<key>.md  a past day (2026-11-12), week (2026-W46), month (2026-11) or
                                      year (2026), compacted into a few lines

Archiving a thread closes it. Swim then compresses the conversation into an entry: what the
thread was for, the decisions made, what was done. The entries, newest first, are the workspace's
changelog. The owner reads it in History, next to Archived, and agents read the files when past
work matters.

The compression is a step (steps.py): one model call with every tool off, paid the way the
workspace's agents are. It runs in the background, since it takes seconds. A thread no agent
answered in gets no entry. A thread that comes back to the inbox leaves History until it is
archived again, and its entry is then written anew if anything was said since.

History is read as an overview. Once a period is over, a routine compacts it into a digest: a day
into 4 lines at most, a week into 6, a month into 10, a year into 26. A day is made from its
entries, a week and a month from their days, a year from its months. The routine looks every hour
and writes what is missing or no longer matches what it was made from; each digest is one step.

The files are the truth. A thread's file only says that its entry is being written, or why the
writing failed, so that neither is lost when Swim restarts.
"""
from __future__ import annotations

import hashlib
import re
import sys
import threading
from datetime import date, timedelta
from pathlib import Path

from . import portrait, records, steps, store

MESSAGE_MAX = 6000  # characters of one message that the model reads
START, END = 20000, 60000  # of a very long thread, it reads the start and the end
LISTED = 10  # entries named in an agent's instructions
_HEAD = re.compile(r"\A# (?P<title>[^\n]*)\n\n(?P<at>\S+) · thread `[0-9a-z-]+`(?: · (?P<said>\d+) messages)?\n+")
_writing: set[tuple[str, str]] = set()
LIMITS = {"day": 4, "week": 6, "month": 10, "year": 26}  # lines a digest may hold; days are compacted first
_NOTE = re.compile(r"\A# [^\n]*\n\n(?P<threads>\d+) threads? · from `(?P<mark>[0-9a-f]+)`\n\n(?P<lines>.*)\Z", re.S)


def place(wid: str) -> Path:
    return store.state_dir(wid) / "history"


def _path(wid: str, tid: str) -> Path:
    if not re.fullmatch(r"[0-9a-z-]+", tid):
        raise KeyError(tid)
    return place(wid) / f"{tid}.md"


def _read(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = _HEAD.match(text)
    return {"thread": path.stem, "title": m["title"] if m else path.stem, "at": m["at"] if m else "",
            "said": int(m["said"] or 0) if m else 0, "text": text[m.end():] if m else text, "state": "done"}


def entries(wid: str) -> list[dict]:
    """The workspace's changelog, newest first: an entry per archived thread, written or on its way."""
    threads = {t["id"]: t for t in store.list_threads(wid)}
    out = [_read(p) for p in place(wid).glob("*.md")]
    out = [e for e in out if e["thread"] not in threads or threads[e["thread"]]["archived"]]
    written = {e["thread"] for e in out}
    for t in threads.values():
        state = (t.get("history") or {}).get("state")
        if not t["archived"] or t["id"] in written or not state:
            continue
        if state == "writing" and (wid, t["id"]) not in _writing:  # Swim restarted while it was written
            state, why = "failed", "Swim restarted before it was written."
        else:
            why = t["history"].get("error", "")
        out.append({"thread": t["id"], "title": t["title"], "at": t["updated"], "said": 0, "text": "",
                    "state": state, "error": why})
    return sorted(out, key=lambda e: (e["at"], e["thread"]), reverse=True)


def recent(wid: str) -> str:
    """The newest entries, as an agent is told about them."""
    done = [e for e in entries(wid) if e["state"] == "done"][:LISTED]
    return "\n".join(f"- {e['at'][:10]} {e['title']} (`{e['thread']}.md`)" for e in done) or "(empty)"


_LOOK = re.compile(r"\.swim/(history|threads)\b(?:/(digests)\b)?(?:/([0-9A-Za-z-]+))?")


def recalled(wid: str, tool: str, inp: dict) -> dict | None:
    """Is this tool call a look into the past? What it looks at, as the owner is shown it:
    `{"kind": "history" | "conversation", "thread": <id or "">, "title": <what it is>}`."""
    if tool not in ("Read", "Grep", "Glob", "Bash"):
        return None
    said = " ".join(str(inp.get(k) or "") for k in ("file_path", "path", "pattern", "command"))
    root = str(store.state_dir(wid))
    for m in _LOOK.finditer(said.replace(root + "/", ".swim/").replace(root, ".swim")):
        where, digest, name = m.groups()
        if where == "threads" and not name:
            continue  # the threads folder itself, not a conversation
        if digest or not name or "-" not in name or len(name) < 15:  # a digest, or the whole changelog
            return {"kind": "history", "thread": "", "title": name or "all entries"}
        try:
            t = store.get_thread(wid, name)
        except Exception:
            t = None
        return {"kind": "conversation" if where == "threads" else "history", "thread": name,
                "title": t["title"] if t else name}
    return None


def _discussion(wid: str, t: dict) -> str:
    """The thread as the model reads it: its messages in order, its plan, the state of its branch."""
    said = "\n\n".join(f"[{m['who']}, {m['time'][:10]}]\n{m['text'][:MESSAGE_MAX]}" for m in t["messages"])
    if len(said) > START + END:
        said = said[:START] + "\n\n[… the middle of the conversation is left out …]\n\n" + said[-END:]
    mark = {"todo": " ", "run": "~", "done": "x", "block": "!"}
    plan = "\n".join(f"{'  ' if k.get('sub') else ''}- [{mark.get(k['status'], ' ')}] {k['title']}"
                     for k in records.plan(wid, t["id"]) or t.get("tasks", []))
    work = store.work(wid, t)
    branch = "" if not work else (f"{work['ahead']} commits are not merged into {work['into']}." if work["ahead"]
                                  else f"Merged into {work['into']}." if work["merged"] else "Nothing was committed.")
    return said + (f"\n\n[Plan: x done, ~ in progress, ! blocked]\n{plan}" if plan else "") \
        + (f"\n\n[The thread's branch]\n{branch}" if branch else "")


def _step():
    import dspy  # takes seconds to import: only when an entry is written

    class ThreadToHistory(dspy.Signature):
        """Write the changelog entry a finished thread of work leaves in its project's history, read
        months later by someone who was not there. State the change itself, matter-of-fact, the way
        a changelog does: "Added table support to the markdown renderer.", never "The thread added…"
        or "The user asked…". Start with a verb in the past tense. Never mention the thread, the
        conversation, the user, the owner, the agent or who asked for what. Keep only what lasts:
        what was decided, what was actually done, and what was ruled out: a cause or an approach that
        was looked into and found wrong, so that whoever takes up the same subject later does not start
        there again. Plain words and short lines. No praise, nothing that was only discussed, and no
        account of the attempts themselves."""
        thread: str = dspy.InputField(desc="the thread: its messages in order, then its plan and the state of its branch")
        summary: str = dspy.OutputField(desc="one or two sentences: what changed, starting with a past-tense verb (Added, Fixed, "
                                                   "Reworked, Removed); then what is left open, if anything (not merged, not built). "
                                                   "When nothing changed: \"No change:\" and the reason in a few words")
        decisions: list[str] = dspy.OutputField(desc="each decision made, with its reason when one was given; none when nothing was decided")
        done: list[str] = dspy.OutputField(desc="each thing done, in the past tense, naming the file or the place when it helps; "
                                                "what was left unfinished comes last, said as such")
        ruled_out: list[str] = dspy.OutputField(desc="each cause or approach that was checked and found wrong, with what showed it: "
                                                     "\"Not the cache: the bug stays with it off.\" Only what the thread's own evidence "
                                                     "settled, never a guess nor an idea nobody tried; none for most threads")

    return ThreadToHistory


def compress(ws: dict, discussion: str) -> dict:
    """One model call: the thread's summary, its decisions, what was done and what was ruled out."""
    got = steps.run(_step(), ws, thread=discussion)
    return {"summary": got.summary, "decisions": got.decisions, "done": got.done, "ruled_out": got.ruled_out}


def write(wid: str, tid: str) -> dict:
    """Compress the thread into its entry and keep it. The entry replaces an earlier one."""
    t = store.get_thread(wid, tid)
    got = compress(store.workspace(wid), _discussion(wid, t))
    lines = [f"# {t['title']}", "", f"{store.now()} · thread `{tid}` · {len(t['messages'])} messages",
             "", " ".join(str(got["summary"]).split())]
    for head, items in (("Decisions", got["decisions"]), ("Done", got["done"]), ("Ruled out", got.get("ruled_out"))):
        items = [" ".join(str(i).split()) for i in items or [] if str(i).strip()]
        if items:
            lines += ["", f"## {head}", *(f"- {i}" for i in items)]
    path = _path(wid, tid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    store.commit(wid, f"History: {t['title']}")
    return _read(path)


def _note(wid: str, tid: str, state: dict | None) -> None:
    with store.lock:
        t = store.get_thread(wid, tid)
        t.pop("history", None)
        if state:
            t["history"] = state
        store.save_thread(t)


def start(wid: str, tid: str, again: bool = False) -> bool:
    """Write the thread's entry in the background. False when there is nothing to write.

    Nothing is written for a thread no agent answered in, nor when its entry already covers
    everything said in it, unless the owner asks for it `again`.
    """
    with store.lock:
        t = store.get_thread(wid, tid)
        path = _path(wid, tid)
        if (wid, tid) in _writing or not any(m["role"] == "agent" for m in t["messages"]):
            return False
        if not again and path.exists() and _read(path)["said"] == len(t["messages"]):
            return False
        _writing.add((wid, tid))
        _note(wid, tid, {"state": "writing"})

    def run() -> None:
        try:
            write(wid, tid)
            _note(wid, tid, None)
            try:  # the people it was about get a line in their timeline
                portrait.mentions(wid, tid, _discussion(wid, store.get_thread(wid, tid)))
            except Exception as exc:
                print(f"swim: the people of thread {tid} were not noted: {exc}", file=sys.stderr)
        except Exception as exc:  # the thread stays archived; History says why and offers to try again
            try:
                _note(wid, tid, {"state": "failed", "error": " ".join(str(exc).split())[:300] or type(exc).__name__})
            except Exception:
                pass
        finally:
            _writing.discard((wid, tid))

    threading.Thread(target=run, daemon=True, name=f"history-{tid}").start()
    return True


# ------------------------------------------------------------------ digests

def _week(d: date) -> str:
    year, week, _ = d.isocalendar()
    return f"{year}-W{week:02d}"


def _label(kind: str, key: str, today: date) -> str:
    if kind == "year":
        return key
    if kind == "month":
        return f"{date.fromisoformat(key + '-01'):%B %Y}"
    if kind == "week":
        mon = date.fromisocalendar(int(key[:4]), int(key[6:]), 1)
        sun = mon + timedelta(days=6)
        return f"Week {int(key[6:])} · {mon.day} {mon:%b} to {sun.day} {sun:%b}"
    d = date.fromisoformat(key)
    return {0: "Today", 1: "Yesterday"}.get((today - d).days) or f"{d:%a} {d.day} {d:%b}" + (f" {d.year}" if d.year != today.year else "")


def _digest(wid: str, key: str) -> dict | None:
    """A digest as it was written: its lines, how many threads it covers, the mark of what it was made from."""
    path = place(wid) / "digests" / f"{key}.md"
    m = _NOTE.match(path.read_text(encoding="utf-8")) if path.exists() else None
    return m and {"threads": int(m["threads"]), "mark": m["mark"],
                  "lines": [line[2:] for line in m["lines"].splitlines() if line.startswith("- ")]}


def _days(found: list[dict], today: date) -> dict[str, list[dict]]:
    days: dict[str, list[dict]] = {}
    for e in found:
        days.setdefault(e["at"][:10] or today.isoformat(), []).append(e)
    return days


def overview(wid: str, today: date | None = None) -> list[dict]:
    """History as the owner reads it, newest first: this week's days, this month's earlier weeks,
    this year's earlier months, then the years. Each holds its digest and, inside, what it was made of,
    down to the entries. A period that has no digest yet shows what is inside it instead."""
    today = today or date.fromisoformat(store.now()[:10])
    monday = today - timedelta(days=today.weekday())

    def node(kind: str, key: str, inside: list) -> dict:
        got = _digest(wid, key) or {}
        return {"kind": kind, "key": key, "label": _label(kind, key, today), "lines": got.get("lines", []), "inside": inside}

    def group(kind: str, key_of, nodes: list[dict]) -> list[dict]:
        keys = list(dict.fromkeys(key_of(n) for n in nodes))  # in the order met, newest first
        return [node(kind, k, [n for n in nodes if key_of(n) == k]) for k in keys]

    out, old = [], {"week": [], "month": [], "year": []}
    for iso, found in _days(entries(wid), today).items():
        d, day = date.fromisoformat(iso), node("day", iso, [{**e, "kind": "entry"} for e in found])
        where = "year" if d.year < today.year else "month" if iso[:7] < today.isoformat()[:7] else "week" if d < monday else ""
        (old[where] if where else out).append(day)
    months = group("month", lambda n: n["key"][:7], old["year"])
    return out + group("week", lambda n: _week(date.fromisoformat(n["key"])), old["week"]) \
        + group("month", lambda n: n["key"][:7], old["month"]) + group("year", lambda n: n["key"][:4], months)


def _digest_step():
    import dspy

    class HistoryToDigest(dspy.Signature):
        """Compact a stretch of a project's history into a few lines, read months later as an
        overview by someone who was not there. Keep what matters most at this distance: what was
        built or changed and the decisions that still hold. One plain sentence per line, the most
        important first, written like a changelog: start with a verb in the past tense (Added, Fixed,
        Reworked) and state the change itself. Never mention threads, the user, the owner or the agent.
        Leave out what changed nothing. Fewer lines when there is less to say. No praise, no dates."""
        period: str = dspy.InputField(desc="the stretch of time the lines cover")
        history: str = dspy.InputField(desc="what happened in it, in order")
        limit: int = dspy.InputField(desc="the most lines allowed")
        lines: list[str] = dspy.OutputField(desc="the lines, never more than the limit")

    return HistoryToDigest


def digest(ws: dict, period: str, text: str, limit: int) -> list[str]:
    """One model call: a period's history in `limit` lines at most."""
    return steps.run(_digest_step(), ws, period=period, history=text, limit=limit).lines


def compact(wid: str, today: date | None = None) -> int:
    """Write the digest of every period that is over and has none, or whose history changed since.
    Returns how many were written."""
    today = today or date.fromisoformat(store.now()[:10])
    monday, ws = today - timedelta(days=today.weekday()), store.workspace(wid)
    spans: dict[str, dict[str, list]] = {kind: {} for kind in LIMITS}
    for iso, found in sorted(_days([e for e in entries(wid) if e["state"] == "done" and e["at"]], today).items()):
        d = date.fromisoformat(iso)
        if d >= today:
            continue
        spans["day"][iso] = sorted(found, key=lambda e: e["at"])
        if d < monday:
            spans["week"].setdefault(_week(d), []).append(iso)
        if iso[:7] < today.isoformat()[:7]:
            spans["month"].setdefault(iso[:7], []).append(iso)
        if d.year < today.year and iso[:7] not in spans["year"].setdefault(iso[:4], []):
            spans["year"][iso[:4]].append(iso[:7])
    folder, wrote = place(wid) / "digests", 0
    gone = [p for p in folder.glob("*.md") if not any(p.stem in keys for keys in spans.values())]
    try:
        for kind, limit in LIMITS.items():
            for key, sources in spans[kind].items():
                if kind == "day":
                    marks, threads = [f"{e['thread']} {e['at']}" for e in sources], len(sources)
                    text = "\n\n".join(f"## {e['title']}\n{e['text'].strip()}" for e in sources)
                else:  # made from the digests of what is inside it
                    had = [(k, g) for k in sources if (g := _digest(wid, k))]
                    marks, threads = [f"{k} {g['mark']}" for k, g in had], sum(g["threads"] for _, g in had)
                    text = "\n\n".join(f"## {k}\n" + "\n".join(f"- {line}" for line in g["lines"]) for k, g in had)
                mark = hashlib.sha1("\n".join(marks).encode()).hexdigest()[:10]
                if not marks or (_digest(wid, key) or {}).get("mark") == mark:
                    continue
                lines = [" ".join(str(line).split()) for line in digest(ws, f"the {kind} {key}", text, limit) if str(line).strip()]
                folder.mkdir(parents=True, exist_ok=True)
                (folder / f"{key}.md").write_text(
                    "\n".join([f"# {key}", "", f"{threads} thread{'s' * (threads != 1)} · from `{mark}`",
                               "", *(f"- {line}" for line in lines[:limit])]) + "\n", encoding="utf-8")
                wrote += 1
    finally:
        for p in gone:  # its threads came back to the inbox
            p.unlink()
        if wrote or gone:
            store.commit(wid, "History: compact")
    return wrote


def routine(every: int = 3600, first: int = 60) -> threading.Event:
    """Compact every workspace's history, shortly after Swim starts and then every hour, so a day
    is compacted soon after it ends even on a computer that was asleep at midnight. Set the event to stop."""
    stop = threading.Event()

    def run() -> None:
        wait = first
        while not stop.wait(wait):
            wait = every
            for ws in store.workspaces():
                try:
                    compact(ws["id"])
                except Exception as exc:  # tried again at the next pass
                    print(f"History of {ws['id']} was not compacted: {exc}", file=sys.stderr)
                if stop.is_set():
                    return

    threading.Thread(target=run, daemon=True, name="history-routine").start()
    return stop
