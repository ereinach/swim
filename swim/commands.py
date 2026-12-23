"""Commands: `!!name` words in a message the owner sends, which change how Swim handles it.

Each command is one entry of COMMANDS. Most tell the agent what to do with the message (`ask`);
`fast` and `go` change how its turn runs (`go`: no approvals for that turn, see `given`), and `later` holds the message until the subscription has room to
spare (see `due`). `local` marks the thread (`local` on it, until `server`): each of its turns is told to run what is heavy on the
workspace's build machine (buildhost.py), not on this computer. The web app completes a command as it is typed, from `GET /api/commands`.
"""

import re
import sys
import threading
import time

COMMANDS = [
    {"name": "later", "about": "Start when the 5-hour window has room to spare",
     "ask": ""},
    {"name": "fast", "about": "Answer in Claude Code's fast mode",
     "ask": ""},
    {"name": "go", "aliases": ["autopilot", "yolo", "epic"], "about": "No approvals for this turn, but payments and deleting production data",
     "ask": "The owner sent this with !!go: for this turn nothing is put to them but a payment and deleting production data, "
            "which Swim still asks about by itself. Do what they asked through to the end, with no confirm block and no stop "
            "to check with them; say in your reply what you did."},
    {"name": "plan", "aliases": ["backlog"], "about": "Turn this into tasks in the backlog, without starting the work",
     "ask": "Turn what this thread asks for into the workspace's backlog: one task, a group of tasks, or several groups, "
            "under a goal if there is one. Add them as task records, with the thread set to this one. Do not start the "
            "work itself: plan it, add it, and say in your reply what you added."},
    {"name": "note", "about": "Keep this as a note in the knowledge base",
     "ask": "This message is a note, a thought to keep. Save it in the knowledge base, in the file and folder where it "
            "fits best (add to one that exists before making a new one), in the owner's words, tidied but not changed. "
            "Do nothing else with it, and say where you saved it."},
    {"name": "people", "about": "Add the people named here to the address book",
     "ask": "Find every person this message talks about in the address book: search the whole book, not only this "
            "workspace. Link the ones you find to this workspace, add what is new about them, log any interaction "
            "described, and add the ones that are not there. Say who you found, added or changed."},
    {"name": "principles", "aliases": ["doctrine"], "about": "Update the principles from this",
     "ask": "Update this workspace's principles from this message. Read it with `curl -s -H \"X-Swim-Agent: $SWIM_AGENT\" "
            "\"$SWIM_URL/api/ws/$SWIM_WS/doctrine\"`, change or add the rule this message calls for, keep the rest as it "
            "is and the rules short, and save the whole text with `-X PUT` on the same address, with `-H 'X-Swim: 1' "
            "-H 'Content-Type: application/json'` and `-d '{\"text\": \"…\"}'`. Show the rule you wrote in your reply."},
    {"name": "local", "aliases": ["mac"], "about": "From now on, this thread's heavy work runs on your build machine, not here",
     "ask": ""},
    {"name": "server", "about": "Back to running all of this thread's work here (undoes !!local)",
     "ask": ""},
    {"name": "agent", "about": "Hand this to the right specialist",
     "ask": "Do not answer this yourself: hand it to the specialist agent best suited to it, in a sub-thread with its id, "
            "the text saying all it needs. If no specialist fits, say so and say which one the owner could hire."},
]
NAMES = {n: c["name"] for c in COMMANDS for n in [c["name"], *c.get("aliases", [])]}
WORD = re.compile(r"(?<!\S)!!([A-Za-z]+)(?!\S)")


def parse(text: str) -> tuple[str, list[str]]:
    """The text without its commands, and the commands, in order. An unknown `!!word` stays in the text."""
    found: list[str] = []

    def take(m: re.Match) -> str:
        name = NAMES.get(m.group(1).lower())
        if not name:
            return m.group(0)
        if name not in found:
            found.append(name)
        return ""

    rest = WORD.sub(take, text)
    return re.sub(r"[ \t]{2,}", " ", rest).strip(), found


GO = re.compile(r"(?m)^Go ahead: ")  # the owner's Go ahead on a confirm card (web/blocks.js): that action is approved


def given(text: str, cmds: list[str], agent: str | None) -> bool:
    """Whether a message lifts the approvals of the turn it starts (`go` on it, read by agent.start): `!!go`, or the
    owner's Go ahead on a confirm card. Only ever the owner's: a message an agent sends (a sub-thread it starts, Zero
    posting in a project) never does, so no agent can lift what is asked of it."""
    return not agent and ("go" in cmds or bool(GO.search(text)))


def off(wid: str) -> dict[str, str]:
    """The commands switched off in a workspace, each with why. One the owner still writes is kept on the
    message, shown crossed out, and does nothing."""
    from . import buildhost, store
    off = {} if store.people_on(wid) else {"people": "People is off in this workspace's Preferences"}
    cfg = buildhost.config(store.workspace(wid))
    if not cfg["host"] or not cfg["user"]:
        off["local"] = "No build machine is set: Preferences → Access, Build machine"
    return off


def asks(names: list[str]) -> list[str]:
    """What the commands of a message ask the agent to do, one line each."""
    by = {c["name"]: c for c in COMMANDS}
    return [f"(From Swim, the owner's !!{n}: {by[n]['ask']})" for n in names if n in by and by[n]["ask"]]


# ------------------------------------------------------------------- later
# A thread sent with !!later waits until the five-hour window is underpaced by half: what is used of
# it is at most half of the share of the window that has gone by. Three hours left (two of five gone,
# 40 %) and 10 % used: it starts. One hour left and 80 % used: it waits for the next window.
WINDOW = 5 * 3600
CHECK_EVERY = 30 * 60


def due(usage: dict | None, now: float | None = None) -> bool:
    """Whether the subscription has room to spare for a thread that waits, from the last usage report."""
    w = ((usage or {}).get("windows") or {}).get("five_hour")
    if not w:  # no report yet, or an API key, which has no window: nothing to wait for
        return True
    now = time.time() if now is None else now
    resets = w.get("resets")
    if not resets or resets <= now:  # that window is over: the next one starts unused
        return True
    used = float(w.get("used") or 0)  # a share, 0 to 1
    gone = min(1.0, max(0.0, 1 - (resets - now) / WINDOW))
    return used <= gone / 2


def waiting(t: dict) -> bool:
    return bool(t.get("later")) and any(m.get("pending") for m in t["messages"])


def wake(port: int) -> list[tuple[str, str]]:
    """Start the threads that wait, if the window has room. The ones it started."""
    from . import agent, store, usage
    if not due(usage.usage()):
        return []
    started = []
    for ws in store.workspaces():
        for t in store.list_threads(ws["id"]):
            if waiting(t) and not t["archived"]:
                store.update_thread(ws["id"], t["id"], later=None)
                agent.start(ws["id"], t["id"], port)
                started.append((ws["id"], t["id"]))
    return started


def routine(port: int, every: int = CHECK_EVERY, first: int = 90) -> threading.Event:
    """Look for threads that wait every half hour. Set the event to stop."""
    stop = threading.Event()

    def run() -> None:
        wait = first
        while not stop.wait(wait):
            wait = every
            try:
                wake(port)
                from . import budget
                budget.wake(port)  # the specialists' turns that wait for the owner's reserve of the subscription
            except Exception as exc:  # tried again at the next pass
                print(f"Threads left for later were not checked: {exc}", file=sys.stderr)

    threading.Thread(target=run, daemon=True, name="later-routine").start()
    return stop

