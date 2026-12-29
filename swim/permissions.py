"""Tool preferences and approvals: what an agent may use without asking.

Every tool has a preference: `allow` (always accept), `ask` (ask every time) or `deny`
(never accept). It is looked up in this order:

1. the thread: tools the owner accepted "for this session" (`session_tools` on the thread);
2. the workspace: `tools` in workspace.json, the fine-tuning (not in Zero: its preferences are the global ones);
3. global: `tools` in `$SWIM_HOME/config.json`;
4. nothing set: ask.

When an agent needs a tool whose preference is `ask`, the gate (gate.py) leaves an approval
on the thread and waits. The owner answers with one of five buttons:

    always   accept, and save `allow` for the workspace
    session  accept, for this thread only
    once     accept this call, and ask again next time
    deny     refuse this call
    never    refuse, and save `deny` for the workspace (undone in Preferences, Agents)

Claude Code only asks for what its permission mode does not already let through: with
"acceptEdits", reading and editing inside the thread's folder never comes here.

A risky call (one the gate puts on its floor: `gate.risk` in "Balanced", `gate.critical` in "Broad" and in a turn sent
with `!!go`) is always
put to the owner, even for a tool that is always accepted or accepted for the session, and
can only be accepted once: "always" and "session" count as "once" for it, and accepting
the same tool for good never settles a risky request waiting beside it.

Zero has a power no other workspace has: it sees every project (`sees`). Its agent reads
inside any workspace's folder without the owner being asked. Reading only, and not the
files where Swim keeps a workspace's keys.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path

from . import friction, store

READS = ("Read", "Grep", "Glob")  # the tools that only look
# In a workspace's `.swim/`: its own keys, and the run files that can carry keys. Never read from Zero unasked.
PRIVATE = ("secrets.json", "runs")
PREFS = ("allow", "ask", "deny")
ANSWERS = ("always", "session", "once", "deny", "never")
BASE = ["Bash", "Edit", "Write", "Read", "WebFetch", "WebSearch"]
REFUSED = "The owner did not accept this {tool} call. Do not try to get the same thing done another way: say what you could not do."
NEVER = "The owner never accepts {tool} in this workspace. Do not try to get the same thing done another way: say what you could not do."


def _name(tool: str) -> str:
    if not re.fullmatch(r"[\w.:-]{1,120}", tool or ""):
        raise ValueError("bad tool name")
    return tool


def _changed(prefs: dict | None, tool: str, pref: str | None) -> dict:
    if pref is not None and pref not in PREFS:
        raise ValueError("unknown preference")
    prefs = dict(prefs or {})
    prefs.pop(_name(tool), None)
    if pref:
        prefs[tool] = pref
    return prefs


def global_prefs() -> dict:
    return store._load_config().get("tools") or {}


def set_global(tool: str, pref: str | None) -> dict:
    """Set a global preference, or clear it with None."""
    with store.lock:
        cfg = store._load_config()
        cfg["tools"] = _changed(cfg.get("tools"), tool, pref)
        store.write_json(store._config_path(), cfg)
        return cfg["tools"]


def set_workspace(wid: str, tool: str, pref: str | None) -> dict:
    """Set a workspace preference, or go back to the global one with None. Zero's are the global ones."""
    wid = store.perimeter(wid)  # a project's are those of the workspace it is in
    if wid == "zero":
        return set_global(tool, pref)
    with store.lock:
        tools = _changed(store.workspace(wid).get("tools"), tool, pref)
        return store.update_workspace(wid, {"tools": tools})["tools"]


def resolve(ws: dict, tool: str) -> str:
    ws = store.inherited(ws)  # a project's are those of the workspace it is in
    own = {} if "zero" in (ws.get("id"), ws.get("under")) else ws.get("tools") or {}
    return own.get(tool) or global_prefs().get(tool) or "ask"


def fold_zero() -> None:
    """Zero's preferences are the global ones. What Zero kept as its own before goes: a tool preference
    moves to the global ones where they have none, its permission mode and model give way to the global ones."""
    with store.lock:
        zero = store.workspace("zero")
        own = zero.get("tools") or {}
        if not (own or zero.get("permission_mode") or zero.get("model") or zero.get("model_source")):
            return
        cfg = store._load_config()
        cfg["tools"] = {**own, **(cfg.get("tools") or {})}
        store.write_json(store._config_path(), cfg)
        store.update_workspace("zero", {"tools": {}, "permission_mode": "", "model": "", "model_source": ""})


# What each notch of the Tools slider (store.TOOL_NOTCHES) lets through by itself, before a tool's preference is read.
# A tool is, at a given mode:
#   "level"   run without asking whatever its preference (but `deny`): Claude Code never asks the gate about it, or the
#             gate's floor (gate.py) is asked about whatever the preference says;
#   "folder"  run without asking inside the thread's folders, asked elsewhere (Careful's edits, Claude Code's acceptEdits);
#   "judge"   Claude Code's own judge passes routine calls and asks for the rest (Balanced, Claude Code's auto);
#   "ask"     the gate asks, unless the tool's preference is `allow`.
# So a preference `allow` goes further than the level for a tool that is not "level" there (`further`). What gate.py
# puts to the owner whatever the mode (what is critical, organizing an account) is asked even then.
EDITS = ("Edit", "Write", "NotebookEdit", "MultiEdit")
LEVELS = {
    "plan": {"tools": dict.fromkeys(READS, "level"), "else": "ask"},
    "default": {"tools": dict.fromkeys(READS, "level"), "else": "ask"},
    "acceptEdits": {"tools": {**dict.fromkeys(READS, "level"), **dict.fromkeys(EDITS, "folder")}, "else": "ask"},
    "auto": {"tools": dict.fromkeys(READS, "level"), "else": "judge"},
    "bypassPermissions": {"tools": {}, "else": "level"},
    "evil": {"tools": {}, "else": "level"},
}


def level(mode: str, tool: str) -> str:
    """How the notch `mode` treats `tool` by itself: "level", "folder", "judge" or "ask" (LEVELS)."""
    at = LEVELS.get(mode) or LEVELS["default"]
    return at["tools"].get(tool, at["else"])


def mode(ws: dict) -> str:
    """The notch this workspace's agents run on: its own, else the global one (as settings.effective says it)."""
    from . import settings
    ws = store.inherited(ws)
    own = "" if ws.get("id") == "zero" else ws.get("permission_mode")
    return own or settings.preferences()["permission_mode"]


def further(ws: dict) -> list[str]:
    """The tools this workspace's own preferences always accept while its notch would ask, or ask its judge, first.
    A workspace's own entries only: the global ones are Settings' (in Zero, they are its own)."""
    ws = store.inherited(ws)
    own = global_prefs() if "zero" in (ws.get("id"), ws.get("under")) else ws.get("tools") or {}
    return sorted(t for t, pref in own.items() if pref == "allow" and level(mode(ws), t) != "level")


def ask_again(wid: str) -> list[str]:
    """The owner's "Make them ask again": each tool of `further` is set back to ask, in this workspace only."""
    with store.lock:
        tools = further(store.workspace(store.perimeter(wid)))
        for tool in tools:
            set_workspace(wid, tool, "ask")
        return tools


def known() -> list[str]:
    """The tools to list in the preferences: the usual ones, then every tool that has one."""
    seen = set(global_prefs())
    for ws in store.workspaces():
        seen |= set(ws.get("tools") or {})
    return BASE + sorted(seen - set(BASE))


def denied(ws: dict) -> list[str]:
    """Tools the agent does not get at all in this workspace."""
    return [tool for tool in known() if resolve(ws, tool) == "deny"]


def _lines(tool_input: dict) -> str:
    """Which part of a file a Read asks for, so two reads of one file can be told apart."""
    try:
        start, count = int(tool_input.get("offset") or 1), int(tool_input.get("limit") or 0)
    except (TypeError, ValueError):
        return ""
    if count:
        return f", lines {start} to {start + count - 1}"
    return f", from line {start}" if start > 1 else ""


def describe(tool: str, tool_input: dict) -> str:
    """What the call would do, short enough to show next to the buttons."""
    # a connection's call is shown whole: who it writes to matters as much as what it reads
    for key in () if tool.startswith("mcp__") else ("command", "file_path", "path", "url", "query", "pattern"):
        if tool_input.get(key):
            return (str(tool_input[key]) + _lines(tool_input))[:2000]
    return json.dumps(tool_input, ensure_ascii=False, indent=1)[:2000] if tool_input else ""


def sees(wid: str, tool: str, tool_input: dict) -> bool:
    """Zero's power: is this call a look inside one of the owner's projects, from Zero?

    A call that names no place looks in the agent's own folder, and never comes here.
    """
    place = tool_input.get("file_path") or tool_input.get("path")
    if wid != "zero" or tool not in READS or not place:
        return False
    real = Path(os.path.realpath(os.path.expanduser(str(place))))
    for ws in store.workspaces():
        root = Path(os.path.realpath(ws["path"]))
        if real == root or root in real.parents:
            inside = real.relative_to(root).parts
            return not (inside[:1] == (".swim",) and inside[1:2] and inside[1] in PRIVATE)
    return False


def pending(t: dict) -> list[dict]:
    return [a for a in t.get("approvals") or [] if not a.get("decision")]


def request(wid: str, tid: str, tool: str, tool_input: dict, risk: str = "") -> dict:
    """The gate asks: answer from the preferences, or leave an approval for the owner."""
    _name(tool)
    with store.lock:
        ws, t = store.workspace(wid), store.get_thread(wid, tid)
        pref = resolve(ws, tool)
        if pref == "deny":
            return {"decision": "deny", "message": NEVER.format(tool=tool)}
        if not risk and (pref == "allow" or tool in (t.get("session_tools") or []) or sees(wid, tool, tool_input)):
            return {"decision": "allow"}
        approval = {"id": secrets.token_hex(4), "tool": tool, "what": describe(tool, tool_input),
                    "time": store.now(), "decision": None}
        if risk:
            approval["risk"] = risk[:300]
        if t.get("voice"):  # a voice session is open: the owner allows it by saying a word (voice.py)
            from . import voice
            approval["word"] = voice.word({a.get("word") for a in pending(t)}, t)
        store.update_thread(wid, tid, approvals=[*(t.get("approvals") or []), approval],
                            unread=True, activity=f"Waiting for you: {tool}")
        return {"decision": "wait", "id": approval["id"]}


def poll(wid: str, tid: str, aid: str) -> dict:
    """The gate checks on its approval. An answered one is handed over once, then forgotten."""
    with store.lock:
        t = store.get_thread(wid, tid)
        approval = next((a for a in t.get("approvals") or [] if a["id"] == aid), None)
        if approval is None:
            return {"decision": "deny", "message": "This request is no longer waiting for the owner."}
        if not approval.get("decision"):
            return {"decision": "wait", "id": aid}
        store.update_thread(wid, tid, approvals=[a for a in t["approvals"] if a["id"] != aid])
        return {"decision": approval["decision"], "message": approval.get("message", "")}


def owner_says(wid: str, tid: str, tool: str, what: str, risk: str, patience: float = 600, critical: bool = False) -> str:
    """Put one risky step to the owner in the thread, whatever the preferences, and wait for their answer.
    Returns "" once they allow it, or why not. The browser's final clicks and typing in a shell come here.
    In a turn the owner sent with `!!go` (`go` on the thread, agent.start) it goes through, unless it is `critical`:
    a payment, or deleting production data (gate.critical)."""
    if not critical and store.get_thread(wid, tid).get("go"):
        return ""
    got = request(wid, tid, tool, {"command": what}, risk)
    end = time.time() + patience
    while got["decision"] == "wait" and time.time() < end:
        time.sleep(1)
        got = poll(wid, tid, got["id"])
    if got["decision"] == "allow":
        return ""
    return got.get("message") or ("The owner has not answered yet: stop here and say what waits for them."
                                  if got["decision"] == "wait" else REFUSED.format(tool=tool))


def answer(wid: str, tid: str, aid: str, choice: str) -> dict:
    """The owner clicked a button. Always, session and never also settle the same tool's other requests."""
    if choice not in ANSWERS:
        raise ValueError("unknown answer")
    with store.lock:
        t = store.get_thread(wid, tid)
        approval = next((a for a in pending(t) if a["id"] == aid), None)
        if approval is None:
            raise KeyError(aid)
        tool = approval["tool"]
        if approval.get("risk") and choice in ("always", "session"):
            choice = "once"  # a call that cannot be taken back is accepted one at a time
        if choice == "always":
            set_workspace(wid, tool, "allow")
        elif choice == "never":
            set_workspace(wid, tool, "deny")
        elif choice == "session":
            t["session_tools"] = sorted({*(t.get("session_tools") or []), tool})
        for a in pending(t):
            settles = choice == "never" or (choice in ("always", "session") and not a.get("risk"))
            if a["id"] == aid or (a["tool"] == tool and settles):
                a["decision"] = "allow" if choice in ("always", "session", "once") else "deny"
                a["message"] = (NEVER if choice == "never" else REFUSED).format(tool=tool)
                if a["decision"] == "deny":  # a rub, for Noctambulist to learn from (friction.py)
                    friction.note(wid, tid, "refused", f"{a['tool']}: {a.get('what', '')}")
        left = pending(t)
        return store.update_thread(wid, tid, approvals=t["approvals"], session_tools=t.get("session_tools") or [],
                                   activity=f"Waiting for you: {left[0]['tool']}" if left else "Working")


# ------------------------------------------------------------------- who is calling
# A thread's agent is started with a badge (`$SWIM_AGENT`) and shows it to the API in the
# `X-Swim-Agent` header. The API then knows the workspace and the thread it speaks for, and
# keeps it to that workspace. A badge is signed with a key only Swim holds, so one cannot be
# made up for another workspace. A call with no badge is taken as the owner's.

def _key() -> bytes:
    path = store.home() / "agents.key"
    with store.lock:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(secrets.token_bytes(32))
            path.chmod(0o600)
        return path.read_bytes()


def badge(wid: str, tid: str) -> str:
    mac = hmac.new(_key(), f"{wid}\n{tid}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{wid}.{tid}.{mac}"


def holder(shown: str) -> tuple[str, str]:
    """The (workspace, thread) a badge speaks for. Raises PermissionError for one Swim did not make."""
    parts = shown.rsplit(".", 2)
    if len(parts) != 3 or not hmac.compare_digest(badge(parts[0], parts[1]), shown):
        raise PermissionError("unknown agent")
    return parts[0], parts[1]
