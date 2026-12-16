"""Claude Code as a runner: `claude -p`, its event stream in stream-json.

Its stream is read by agent._tail, the shape Swim was built on; this module holds its command line.
Standard library only.
"""
from __future__ import annotations

import json

NAME = "Claude Code"
PROGRAM = "claude"
MISSING = "Claude Code is not installed or not on the PATH. Install it and sign in with `claude`, then reply here."
MODE = {"evil": "bypassPermissions"}  # Swim's modes that Claude Code knows under another name
# What only this runner does. Another runner says, for each, what it does instead (agent.py asks `can`).
FEATURES = {"fork", "regenerate", "compact", "plugins", "fast", "approvals", "news", "suggestions", "limits", "hooks"}


def command(job: dict) -> tuple[list[str], dict]:
    """The command line of one turn, and what it adds to the environment (nothing: its keys are in a private file)."""
    mode = job["mode"]
    cmd = [job["program"], "-p", "--output-format", "stream-json", "--verbose",
           "--permission-mode", MODE.get(mode, mode),
           "--append-system-prompt", job["system"],
           # Claude Code otherwise keeps a session's first system prompt for good: doctrine,
           # knowledge and resources edited later would never reach the thread
           "--system-prompt-snapshot", "off",
           # the agent sees the workspace's connections only, not the owner's own MCP servers,
           # claude.ai connectors, plugins, hooks and allow rules (their user settings);
           # the folder's .claude/ settings still apply
           "--strict-mcp-config", "--setting-sources", "project,local"]
    for d in job["add_dirs"]:  # the knowledge base, the history, the uploads, the agent's folders
        cmd += ["--add-dir", d]
    if job.get("plugin"):  # the skills library, as skills the owner calls with /<id>
        cmd += ["--plugin-dir", job["plugin"]]
    # Anything Claude Code would stop and ask for goes to the gate, which asks the owner in the thread.
    gate = {"mcpServers": {"swim": {"command": job["gate"][0], "args": job["gate"][1:]}}}
    configs = [json.dumps(gate)] + ([job["mcp_file"]] if job.get("mcp_file") else [])
    cmd += ["--mcp-config", *configs, "--permission-prompt-tool", "mcp__swim__approve"]
    if job["never"]:
        cmd += ["--disallowedTools", ",".join(job["never"])]
    model = job["model"]
    if model:
        cmd += ["--model", model]
    # an overloaded or unavailable model hands the turn to another one rather than failing it
    cmd += ["--fallback-model", job.get("fallback") or ("opus" if "sonnet" in model else "sonnet")]  # a fix's: the other strong one
    if job.get("effort"):  # "" lets Claude Code choose
        cmd += ["--effort", job["effort"]]
    # the reply shows as it is written, and Claude Code guesses the owner's next message
    cmd += ["--include-partial-messages", "--prompt-suggestions", "--name", job["title"]]
    cmd += ["--settings", json.dumps(_settings(job))]
    if job.get("session"):
        cmd += ["--resume", job["session"]]
        if job.get("fork"):  # a sub-thread's first turn carries on from a copy of its parent's conversation
            cmd += ["--fork-session"]
        if job.get("at"):  # the session as it was before the reply being written again, or the message forked from (rewind.py)
            cmd += ["--resume-session-at", job["at"]]
    return cmd, {}


def _settings(job: dict) -> dict:
    """Claude Code's settings for the turn: the gate's hooks, and fast mode."""
    hook, risky = job["hook"], job["risky"]
    out = {}
    # after each tool call, what the owner sent "immediately" during the turn reaches the agent (urgent)
    out["hooks"] = {"PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": hook + " news"}]}]}
    # Balanced and Broad: their floor is still put to the owner. In every mode: organizing an account (gate.py)
    # Free: no floor at all, nothing is ever asked
    # A specialist: what it may write to people is checked on every call, in every mode, Free too (gate.writes)
    if job["mode"] != "evil" or job.get("specialist"):
        out["hooks"]["PreToolUse"] = [{"matcher": "*" if risky or job.get("specialist") else "mcp__.*",
                                       "hooks": [{"type": "command", "command": hook + " hook"}]}]
    if job.get("did"):  # say what it ran, for the habits that listen to it (gate.py)
        out["hooks"]["PostToolUse"].append({"matcher": "Bash", "hooks": [{"type": "command", "command": hook + " did"}]})
    if job.get("fast"):  # !!fast: this turn in Claude Code's fast mode
        out["fastMode"] = True
    return out
