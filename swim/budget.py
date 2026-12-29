"""What the specialists spend, and the reserve that keeps the owner's share of the subscription.

The agents and the owner share one subscription: its five-hour and weekly windows (usage.py). A specialist works on
its own clock, so it could use up the window the owner needs. The rule is a reserve, not a cap: a turn of a
specialist that the owner did not ask for (its calendar, a habit, Swim) waits while less than `reserve` % of a window
is left, and starts by itself when there is room again (`wake`, from the later routine of commands.py). What the owner
sends always runs. A turn already running is never cut: half a turn leaves half a file.

Each run's cost, as Claude Code reports it (`total_cost_usd`: what the same tokens would cost on the API, a measure of
size on a subscription), is written in Zero's `runs/spend.json`, per agent and per day. A specialist's page shows its
week, and the cards it left waiting for the owner; its prompt says the same, with what is left of the windows, so it
plans its work around them. No model, standard library only.

    runs/spend.json    {"<agent id>": {"YYYY-MM-DD": {"usd": 1.23, "runs": 2}}}, Main as "main:<workspace>"
"""
from __future__ import annotations

import threading
from datetime import date, timedelta

from . import store

RESERVE = 30  # % of each window kept for the owner, by default
KEEP = 60  # days of spend kept
OWNER = {"You"}  # who a message the owner sent is signed by (Zero's agent sending for them counts too: agent.FROM_ZERO)
_lock = threading.Lock()
WAITS = ("(From Swim: this turn waits. Less than {reserve} % of the subscription's {window} window is left, and that share "
         "is kept for the owner. It starts by itself when there is room again.)")


def _path():
    return store.state_dir("zero") / "runs" / "spend.json"


def reserve() -> int:
    """The share of each window kept for the owner, in %, from Zero's preferences."""
    from . import settings
    try:
        return max(0, min(90, int(settings.preferences().get("agent_reserve", RESERVE))))
    except (TypeError, ValueError):
        return RESERVE


def left(usage: dict | None, now: float | None = None) -> dict[str, float]:
    """What is left of each window still running, a share 0 to 1. A window that reset starts unused."""
    import time
    now = time.time() if now is None else now
    out = {}
    for name, w in ((usage or {}).get("windows") or {}).items():
        if not isinstance(w, dict) or w.get("used") is None:
            continue
        resets = w.get("resets")
        out[name] = 1.0 if resets and resets <= now else max(0.0, 1 - float(w["used"]))
    return out


def short(usage: dict | None, now: float | None = None, keep: int | None = None) -> str:
    """The window that has less than the reserve left, or "" when there is room (or no report: an API key has none)."""
    keep = reserve() if keep is None else keep
    low = [(v, k) for k, v in left(usage, now).items() if v * 100 < keep]
    return min(low)[1] if low else ""


def window_name(key: str) -> str:
    return {"five_hour": "five-hour", "seven_day": "weekly"}.get(key, key.replace("_", " "))


def owners(pending: list[dict]) -> bool:
    """Whether the owner sent one of the messages a turn would answer."""
    from . import agent
    return any(m.get("who") in OWNER or m.get("who") == agent.FROM_ZERO for m in pending)


def holds(t: dict, pending: list[dict]) -> str:
    """The window a turn waits for, or "": a specialist's that the owner did not ask for, and any agent's turn that
    it takes by itself (onward.py). What the owner sends never waits."""
    from . import onward
    if owners(pending) or not (t.get("agent_id") or onward.mine(pending)):
        return ""
    from . import usage
    return short(usage.usage())


# ------------------------------------------------------------------- what each agent spends

def key(wid: str, aid: str) -> str:
    return aid or f"main:{wid}"


def spent(wid: str, aid: str, usd: float | None, day: date | None = None) -> None:
    """Write down a run's cost under its agent and day."""
    if not usd:
        return
    day = (day or date.today()).isoformat()
    with _lock:
        data = store.read_json(_path()) or {}
        days = data.setdefault(key(wid, aid), {})
        d = days.setdefault(day, {"usd": 0.0, "runs": 0})
        d["usd"], d["runs"] = round(d["usd"] + float(usd), 4), d["runs"] + 1
        floor = (date.today() - timedelta(days=KEEP)).isoformat()
        for k in list(days):
            if k < floor:
                del days[k]
        store.write_json(_path(), data)


def week(aid: str, today: date | None = None) -> dict:
    """An agent's last seven days and the seven before: cost and runs."""
    today = today or date.today()
    days = (store.read_json(_path()) or {}).get(aid) or {}
    out = {"usd": 0.0, "runs": 0, "before": 0.0}
    for k, d in days.items():
        ago = (today - date.fromisoformat(k)).days
        if 0 <= ago < 7:
            out["usd"] += d["usd"]
            out["runs"] += d["runs"]
        elif 7 <= ago < 14:
            out["before"] += d["usd"]
    out["usd"], out["before"] = round(out["usd"], 2), round(out["before"], 2)
    return out


def cards(aid: str) -> list[dict]:
    """The emails and messages an agent wrote that wait for the owner (neither sent nor saved as a draft), every workspace."""
    out = []
    for ws in store.workspaces():
        for h in store.thread_heads(ws["id"]):  # the heads are kept: only this agent's threads are read whole
            if h.get("agent_id") != aid or h.get("archived"):
                continue
            t = store.get_thread(ws["id"], h["id"])
            n = sum(1 for m in t["messages"] if m["role"] == "agent"
                    for e in m.get("emails") or [] if not e.get("sent") and not e.get("drafted"))
            if n:
                out.append({"workspace": ws["id"], "thread": t["id"], "title": t["title"], "count": n})
    return out


def held(aid: str) -> list[dict]:
    """An agent's turns that wait for the reserve, every workspace."""
    return [{"workspace": ws["id"], "thread": h["id"], "title": h["title"], **h["reserve"]}
            for ws in store.workspaces() for h in store.thread_heads(ws["id"])
            if h.get("agent_id") == aid and h.get("reserve") and not h.get("archived")]


def view(aid: str) -> dict:
    """What an agent's page shows."""
    from . import usage
    u = usage.usage()
    return {"week": week(aid), "cards": cards(aid), "held": held(aid), "reserve": reserve(),
            "left": {window_name(k): round(v * 100) for k, v in left(u).items()}, "short": window_name(short(u)) if short(u) else ""}


def prompt(wid: str, aid: str) -> str:
    """The specialist's budget, for its prompt: so it plans around it rather than meets a wall."""
    from . import usage
    w, keep, u = week(aid), reserve(), usage.usage()
    lefts = ", ".join(f"{round(v * 100)} % of the {window_name(k)} window" for k, v in left(u).items())
    waiting = sum(c["count"] for c in cards(aid))
    return f"""
### Your budget
You share the owner's subscription. {f"Left now: {lefts}." if lefts else "Swim has no report of the windows yet."} {keep} % of each window is kept for the owner: while less is left, your turns that the owner did not ask for wait, and start by themselves once there is room. A turn that started always finishes.
- Your last seven days: ${w['usd']:.2f} over {w['runs']} run{'s' if w['runs'] != 1 else ''} (the seven before: ${w['before']:.2f}). Measured as the API would bill the tokens.
- When little is left, do what matters most first (what is urgent, what the owner asked), and leave the rest for a later turn with a line saying so. Reading less is the cheapest saving: search before you read whole files or long pages.
- {f"{waiting} of your emails and messages wait for the owner to send them. Prefer improving those to writing more." if waiting else "None of your emails or messages wait for the owner."}
"""


def wake(port: int) -> list[tuple[str, str]]:
    """Start the specialists' turns that wait for the reserve, if there is room now."""
    from . import agent, usage
    if short(usage.usage()):
        return []
    started = []
    for ws in store.workspaces():
        for t in store.list_threads(ws["id"]):
            if t.get("reserve") and not t.get("archived") and any(m.get("pending") for m in t["messages"]):
                store.update_thread(ws["id"], t["id"], reserve=None)
                agent.start(ws["id"], t["id"], port)
                started.append((ws["id"], t["id"]))
    return started
