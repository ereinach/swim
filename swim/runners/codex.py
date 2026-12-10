"""OpenAI's Codex CLI as a runner: `codex exec --json`, its events in JSON Lines.

Built to Codex's documentation (developers.openai.com/codex: non-interactive mode, the command-line
and configuration references), not yet run against the real program by Swim's tests.

One turn is one `codex exec` (the first) or `codex exec resume <thread id>` (the next), the prompt on
stdin (`-`). Everything is passed on the command line, never written to the owner's ~/.codex:
- Swim's system prompt goes in as `developer_instructions` (`-c`), on every turn, as Claude Code's
  is: what changed in the knowledge base reaches the thread. The folder's AGENTS.md still applies.
- The workspace's connections and apps are `mcp_servers.<name>` (`-c`); their keys are handed through
  the environment (`env_vars`, `env_http_headers`), never written in the command line.
- Swim's permission modes become Codex's sandbox (`sandbox_mode`), approvals off: `codex exec`
  cannot stop and ask, and Codex has no tool to hand a question to, as Claude Code has. See SECURITY.md.

What Codex does not have is said in FEATURES' absence, and agent.py degrades each (see `can`).
Standard library only.
"""
from __future__ import annotations

import json
import re
import shlex
import time
from pathlib import Path

NAME = "Codex"
PROGRAM = "codex"
MISSING = ("Codex is not installed or not on the PATH. Install it (`npm install -g @openai/codex`) and sign in with "
           "`codex login`, then reply here. Or pick Claude Code under Preferences → Agents.")
SIGNED_OUT = ("**Codex is not signed in on this computer.** Its login was refused{why}. Run `codex login` in a "
              "terminal, then reply here and I will send your message again.")
FEATURES: set[str] = set()  # none of Claude Code's own (runners/claude.py FEATURES)

# Swim's permission modes, as Codex's sandbox. Approvals are always off: nothing could answer them.
SANDBOX = {"plan": "read-only", "default": "workspace-write", "acceptEdits": "workspace-write",
           "auto": "workspace-write", "bypassPermissions": "danger-full-access"}
# Claude's model names mean nothing to Codex: they are left out, and Codex runs on its own default.
CLAUDE_MODEL = re.compile(r"^(claude|opus|sonnet|haiku|fable)\b", re.I)
EFFORTS = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "xhigh"}


def toml(v) -> str:
    """A value as TOML, for a `-c key=value` override."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{key(k)} = {toml(x)}" for k, x in v.items()) + "}"
    s = str(v).replace("\x7f", "")  # TOML refuses DEL in a string; JSON's escapes are TOML's for the rest
    return json.dumps(s, ensure_ascii=False)


def key(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k, ensure_ascii=False)


def model_of(model: str) -> str:
    return "" if not model or CLAUDE_MODEL.match(model) else model


def servers(mcp: dict) -> tuple[list[str], dict]:
    """The workspace's MCP servers as `-c` overrides, and the environment that carries their keys."""
    args, env = [], {}
    for name, s in mcp.items():
        cfg: dict = {}
        if s.get("command"):
            cfg["command"], cfg["args"] = s["command"], list(s.get("args") or [])
            plain = {k: v for k, v in (s.get("env") or {}).items() if k == "PATH"}
            secret = {k: v for k, v in (s.get("env") or {}).items() if k != "PATH"}
            if plain:
                cfg["env"] = plain
            if secret:  # forwarded from Codex's own environment by name
                env.update(secret)
                cfg["env_vars"] = sorted(secret)
        elif s.get("url"):
            cfg["url"] = s["url"]
            heads = {}
            for h, v in (s.get("headers") or {}).items():
                var = re.sub(r"[^A-Z0-9]+", "_", f"SWIM_MCP_{name}_{h}".upper())
                env[var], heads[h] = v, var
            if heads:
                cfg["env_http_headers"] = heads
        else:
            continue
        cfg["tool_timeout_sec"] = 600  # an app's call may take a while
        args += ["-c", f"mcp_servers.{key(name)}={toml(cfg)}"]
    return args, env


def command(job: dict) -> tuple[list[str], dict]:
    """The command line of one turn, and the environment it adds (the MCP servers' keys)."""
    mode = job["mode"]
    cmd = [job["program"], "exec", "--json", "--skip-git-repo-check", "-C", job["cwd"]]
    if mode == "evil":  # Chaotic evil: no sandbox and nothing asked, as with Claude Code
        cmd += ["--dangerously-bypass-approvals-and-sandbox"]
    else:
        sandbox = SANDBOX.get(mode, "workspace-write")
        cmd += ["--sandbox", sandbox, "-c", 'approval_policy="never"']
        if sandbox == "workspace-write":
            # the agent reaches Swim (its API, on this computer) with curl: the network stays open;
            # it writes in the knowledge base, the history, the uploads and its own folders too
            cmd += ["-c", "sandbox_workspace_write.network_access=true",
                    "-c", f"sandbox_workspace_write.writable_roots={toml(job['add_dirs'])}"]
    cmd += ["-c", f"developer_instructions={toml(job['system'])}"]
    more, env = servers(job.get("servers") or {})
    cmd += more
    model = model_of(job.get("model") or "")
    if model:
        cmd += ["-m", model]
    if job.get("effort") in EFFORTS:
        cmd += ["-c", f"model_reasoning_effort={toml(EFFORTS[job['effort']])}"]
    if job.get("session"):
        cmd += ["resume", job["session"]]
    cmd += ["-"]  # the prompt, from stdin
    return cmd, env


# ------------------------------------------------- reading its events

def _shell(cmd: str) -> str:
    """The command it ran, without the `bash -lc` Codex wraps it in."""
    try:
        parts = shlex.split(cmd)
    except ValueError:
        return cmd
    if len(parts) == 3 and Path(parts[0]).name in ("bash", "sh", "zsh") and parts[1] in ("-lc", "-c"):
        return parts[2]
    return cmd


def _line(s: str) -> str:
    s = str(s or "").strip()
    return s.splitlines()[0][:90] if s else ""


def read(ev: dict, seen: set) -> list[dict]:
    """One event of `codex exec --json`, as Swim's neutral events (runners/__init__.py). `seen` holds the
    items already announced, so an item reported both started and completed counts once."""
    kind = ev.get("type")
    if kind == "thread.started":
        return [{"kind": "session", "id": ev.get("thread_id")}]
    if kind == "turn.started":
        return [{"kind": "activity", "text": "Thinking"}]
    if kind == "turn.completed":
        u = ev.get("usage") or {}
        return [{"kind": "tokens", "input": int(u.get("input_tokens") or 0), "cached": int(u.get("cached_input_tokens") or 0),
                 "output": int(u.get("output_tokens") or 0) + int(u.get("reasoning_output_tokens") or 0)},
                {"kind": "done", "error": None}]
    if kind == "turn.failed":
        return [{"kind": "done", "error": str((ev.get("error") or {}).get("message") or "The turn failed.")}]
    if kind == "error":
        return [{"kind": "error", "text": str(ev.get("message") or "")}]
    if kind not in ("item.started", "item.updated", "item.completed"):
        return []
    item = ev.get("item") or {}
    it, iid, done = item.get("type"), item.get("id"), kind == "item.completed"
    first = iid not in seen
    seen.add(iid)
    if it == "agent_message":
        return [{"kind": "text", "text": item.get("text") or ""}] if done and (item.get("text") or "").strip() else []
    if it == "reasoning":
        return [{"kind": "activity", "text": "Thinking"}]
    if it == "todo_list":
        return [{"kind": "activity", "text": "Planning"}]
    if it == "error":
        return [{"kind": "error", "text": str(item.get("message") or "")}]
    if not first:
        return []
    if it == "command_execution":
        cmd = _shell(str(item.get("command") or ""))
        return [{"kind": "activity", "text": _line(f"Running {cmd}")},
                {"kind": "tool", "name": "Bash", "input": {"command": cmd}},
                {"kind": "command", "command": cmd}]
    if it == "file_change":
        changes = [c for c in item.get("changes") or [] if isinstance(c, dict) and c.get("path")]
        out = [{"kind": "tool", "name": "Edit", "input": {"file_path": c["path"]}} for c in changes]
        if changes:
            out.insert(0, {"kind": "activity", "text": _line(f"Editing {Path(changes[0]['path']).name}")})
        return out
    if it == "mcp_tool_call":
        server, tool = str(item.get("server") or ""), str(item.get("tool") or "")
        inp = item.get("arguments") if isinstance(item.get("arguments"), dict) else {}
        return [{"kind": "activity", "text": _line(f"{server} · {tool}")},
                {"kind": "tool", "name": f"mcp__{server}__{tool}", "input": inp}]
    if it == "web_search":
        q = str(item.get("query") or "")
        return [{"kind": "activity", "text": _line(f"Searching the web {q}")},
                {"kind": "tool", "name": "WebSearch", "input": {"query": q}}] if q else []
    return []


# ------------------------------------------------- what went wrong

AUTH_RE = re.compile(r"\b401\b|unauthori[sz]ed|not logged in|log ?in again|codex login|sign in again|"
                     r"refresh token|token (?:has )?expired|invalid api key|incorrect api key", re.I)
LIMIT_RE = re.compile(r"usage limit|rate limit|\b429\b|too many requests|quota", re.I)
PASSING_RE = re.compile(r"stream disconnected|reconnecting|connection (?:reset|closed|refused)|"
                        r"\b5\d\d\b|server error|temporarily", re.I)
_UNITS = {"day": 86400, "hour": 3600, "minute": 60, "min": 60, "second": 1, "sec": 1}


def trouble(text: str) -> str | None:
    """What an error says: "auth" (the login refused), "limit" (the plan's allowance used up), or None."""
    if AUTH_RE.search(text or ""):
        return "auth"
    if LIMIT_RE.search(text or ""):
        return "limit"
    return None


def passing(text: str) -> bool:
    """Codex's own words for an error that passes (agent.transient knows the rest)."""
    return bool(PASSING_RE.search(text or ""))


def resets(text: str, now: float | None = None) -> int | None:
    """When a usage limit resets, from "try again in 2 days 3 hours 5 minutes", or None when it does not say."""
    m = re.search(r"try again in ((?:\s*\d+\s*(?:days?|hours?|minutes?|mins?|seconds?|secs?),?(?:\s*and)?)+)", text or "", re.I)
    if not m:
        return None
    secs = sum(int(n) * _UNITS[u.lower()]
               for n, u in re.findall(r"(\d+)\s*(day|hour|minute|min|second|sec)s?", m.group(1), re.I))
    return int((time.time() if now is None else now) + secs) if secs else None
