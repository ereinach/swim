"""Codex as a runner (runners/codex.py), against recorded event streams written from Codex's documentation.

Codex itself is never run: a stand-in on the PATH notes how it was called and plays a fixture.
"""
import json
import os
import shutil
import time
from pathlib import Path

import pytest

from swim import agent, auth, runners, settings, steps, store
from swim.runners import claude, codex

REAL_WHICH = shutil.which
FIXTURES = Path(__file__).parent / "fixtures" / "codex"

FAKE_CODEX = r'''#!/usr/bin/env python3
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "seen.jsonl"), "a") as f:
    f.write(json.dumps({"args": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(),
                        "env": {k: v for k, v in os.environ.items() if k.startswith(("SWIM_", "MY_"))}}) + "\n")
play = open(os.path.join(here, "play")).read().strip() if os.path.exists(os.path.join(here, "play")) else "turn"
sys.stdout.write(open(os.path.join(os.environ["CODEX_FIXTURES"], play + ".jsonl")).read())
sys.stdout.flush()
'''


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)

    def which(name, *args, **kw):  # neither real agent: only the stand-in, under tmp_path
        found = REAL_WHICH(name, *args, **kw)
        return None if name in ("claude", "codex") and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    return tmp_path


@pytest.fixture
def fake_codex(home, monkeypatch):
    bin_dir = home / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "codex"
    exe.write_text(FAKE_CODEX)
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("CODEX_FIXTURES", str(FIXTURES))
    settings.set_preferences(runner="codex")
    return bin_dir


def _seen(bin_dir):
    return [json.loads(x) for x in (bin_dir / "seen.jsonl").read_text().splitlines()]


def _wait_idle(wid, tid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        t = store.get_thread(wid, tid)
        if not agent.running(t) and (wid, tid) not in agent._watchers:
            return t
        time.sleep(0.1)
    raise AssertionError("agent still running")


def _events(name):
    seen, out = set(), []
    for line in (FIXTURES / f"{name}.jsonl").read_text().splitlines():
        out += codex.read(json.loads(line), seen)
    return out


# ------------------------------------------------- the command line

JOB = {"program": "/bin/codex", "mode": "acceptEdits", "cwd": "/w/t", "system": 'Be "kind".\nÉtoile 🌟',
       "add_dirs": ["/w/k", "/w/up"], "servers": {}, "model": "", "effort": "", "session": ""}


def test_the_first_turn_starts_a_codex_exec_with_the_prompt_on_stdin():
    cmd, env = codex.command(JOB)
    assert cmd[:6] == ["/bin/codex", "exec", "--json", "--skip-git-repo-check", "-C", "/w/t"]
    assert cmd[cmd.index("--sandbox") + 1] == "workspace-write" and 'approval_policy="never"' in cmd
    assert "sandbox_workspace_write.network_access=true" in cmd  # the agent reaches Swim's API
    assert 'sandbox_workspace_write.writable_roots=["/w/k", "/w/up"]' in cmd
    assert 'developer_instructions="Be \\"kind\\".\\nÉtoile 🌟"' in cmd  # a TOML string, not surrogates
    assert cmd[-1] == "-" and "resume" not in cmd and "-m" not in cmd and env == {}


def test_the_next_turns_resume_the_thread():
    cmd, _ = codex.command({**JOB, "session": "th-1"})
    assert cmd[-3:] == ["resume", "th-1", "-"]
    assert cmd.index("--sandbox") < cmd.index("resume")  # exec's options go before resume


@pytest.mark.parametrize("mode,flag", [("plan", "read-only"), ("default", "workspace-write"), ("auto", "workspace-write"),
                                       ("bypassPermissions", "danger-full-access")])
def test_permission_modes_become_codex_sandboxes(mode, flag):
    cmd, _ = codex.command({**JOB, "mode": mode})
    assert cmd[cmd.index("--sandbox") + 1] == flag
    assert ("sandbox_workspace_write.network_access=true" in cmd) == (flag == "workspace-write")


def test_chaotic_evil_runs_with_no_sandbox():
    cmd, _ = codex.command({**JOB, "mode": "evil"})
    assert "--dangerously-bypass-approvals-and-sandbox" in cmd and "--sandbox" not in cmd


def test_claude_models_are_left_out_and_others_passed():
    assert "-m" not in codex.command({**JOB, "model": "claude-opus-5-5"})[0]
    cmd, _ = codex.command({**JOB, "model": "gpt-5-codex", "effort": "max"})
    assert cmd[cmd.index("-m") + 1] == "gpt-5-codex" and 'model_reasoning_effort="xhigh"' in cmd


def test_mcp_servers_keep_their_keys_out_of_the_command_line():
    servers = {"composio": {"type": "http", "url": "https://x/mcp", "headers": {"x-api-key": "secret-1"}},
               "figma": {"type": "stdio", "command": "/bin/npx", "args": ["-y", "figma"], "env": {"FIGMA_KEY": "secret-2", "PATH": "/bin"}}}
    cmd, env = codex.command({**JOB, "servers": servers})
    assert not any("secret" in c for c in cmd)
    assert 'mcp_servers.composio={url = "https://x/mcp", env_http_headers = {x-api-key = "SWIM_MCP_COMPOSIO_X_API_KEY"}, tool_timeout_sec = 600}' in cmd
    assert 'mcp_servers.figma={command = "/bin/npx", args = ["-y", "figma"], env = {PATH = "/bin"}, env_vars = ["FIGMA_KEY"], tool_timeout_sec = 600}' in cmd
    assert env == {"SWIM_MCP_COMPOSIO_X_API_KEY": "secret-1", "FIGMA_KEY": "secret-2"}


def test_claude_code_keeps_its_command_line():
    cmd, env = claude.command({**JOB, "program": "/bin/claude", "gate": ["/py", "/g.py"], "hook": "/py /g.py",
                               "mcp_file": "", "never": ["AskUserQuestion"], "title": "T", "risky": "", "plugin": "",
                               "session": "s-1", "fork": True})
    assert cmd[-3:] == ["--resume", "s-1", "--fork-session"] and env == {}
    assert cmd[cmd.index("--permission-mode") + 1] == "acceptEdits" and "--fallback-model" in cmd


# ------------------------------------------------- its events

def test_a_turn_reads_into_swims_neutral_events():
    ev = _events("turn")
    kinds = [e["kind"] for e in ev]
    assert ev[0] == {"kind": "session", "id": "0199a213-81c0-7800-8aa1-bbab2a035a53"}
    assert [e["text"] for e in ev if e["kind"] == "text"] == ["Reading the README first.", "Done: notes.md is written."]
    tools = [(e["name"], e["input"]) for e in ev if e["kind"] == "tool"]
    assert tools == [("Bash", {"command": "cat README.md"}), ("Edit", {"file_path": "notes.md"}),
                     ("mcp__composio__COMPOSIO_SEARCH_TOOLS", {"queries": [{"use_case": "read mail"}]}),
                     ("WebSearch", {"query": "codex exec json events"})]  # each item once, started or completed
    assert {"kind": "activity", "text": "Running cat README.md"} in ev
    assert [e for e in ev if e["kind"] == "command"] == [{"kind": "command", "command": "cat README.md"}]
    assert ev[-2] == {"kind": "tokens", "input": 24763, "cached": 24448, "output": 186} and ev[-1] == {"kind": "done", "error": None}
    assert kinds.count("done") == 1


def test_errors_say_what_they_are():
    auth_ev = _events("auth")
    assert auth_ev[-1]["kind"] == "done" and codex.trouble(auth_ev[-1]["error"]) == "auth"
    limit = _events("limit")[-1]["error"]
    assert codex.trouble(limit) == "limit" and codex.resets(limit, now=1000) == 1000 + 2 * 3600 + 5 * 60
    assert codex.trouble("The tests failed.") is None and codex.resets("You've hit your usage limit.") is None
    assert codex.passing(_events("dropped")[-1]["error"])


# ------------------------------------------------- a workspace on Codex

def test_a_workspace_on_codex_runs_codex_and_shows_its_reply(fake_codex):
    t = store.create_thread("zero", "Write notes")
    agent.start("zero", t["id"], 4747)
    t = _wait_idle("zero", t["id"])
    call = _seen(fake_codex)[0]
    assert call["args"][:3] == ["exec", "--json", "--skip-git-repo-check"] and call["args"][-1] == "-"
    assert call["stdin"] == "Write notes" and call["env"]["SWIM_THREAD"] == t["id"]
    assert any(a.startswith("developer_instructions=") for a in call["args"])
    last = t["messages"][-1]
    assert last["text"] == "Done: notes.md is written." and last["model"] == "Codex"
    assert last["tokens"] == {"input": 24763, "cached": 24448, "output": 186}
    assert t["session_id"] == "0199a213-81c0-7800-8aa1-bbab2a035a53" and t["runner"] == "codex"
    assert any(s.get("title", "").startswith("Searched") for s in last.get("sources", []))  # consulted

    store.add_message("zero", t["id"], "You", "user", "And then?", pending=True)
    agent.start("zero", t["id"], 4747)
    _wait_idle("zero", t["id"])
    assert _seen(fake_codex)[1]["args"][-3:] == ["resume", "0199a213-81c0-7800-8aa1-bbab2a035a53", "-"]


def test_a_refused_codex_login_keeps_the_message_for_later(fake_codex):
    (fake_codex / "play").write_text("auth")
    t = store.create_thread("zero", "hello")
    agent.start("zero", t["id"], 4747)
    t = _wait_idle("zero", t["id"])
    assert "Codex is not signed in" in t["messages"][-1]["text"] and t["needs_you"]
    assert t["auth_retry"] == [0] and t["session_id"] is None
    assert auth.state()["status"] != "signed_out"  # Claude Code's login is not touched


def test_a_codex_usage_limit_waits_for_its_reset(fake_codex):
    (fake_codex / "play").write_text("limit")
    t = store.create_thread("zero", "hello")
    agent.start("zero", t["id"], 4747)
    t = _wait_idle("zero", t["id"])
    assert t["limit"]["resets"] and t["limit"]["resets"] > time.time() + 7000


def test_a_dropped_stream_is_retried_by_itself(fake_codex):
    (fake_codex / "play").write_text("dropped")
    t = store.create_thread("zero", "hello")
    agent.start("zero", t["id"], 4747)
    t = _wait_idle("zero", t["id"])
    assert t["failed"]["auto"] and "stopped before finishing" in t["messages"][-1]["text"]


def test_a_reconnect_notice_does_not_end_the_turn(fake_codex):
    (fake_codex / "play").write_text("reconnect")
    t = store.create_thread("zero", "hello")
    agent.start("zero", t["id"], 4747)
    t = _wait_idle("zero", t["id"])
    assert t["messages"][-1]["text"] == "Back, and done." and not t.get("failed")


def test_codex_missing_says_how_to_get_it(home):
    settings.set_preferences(runner="codex")
    t = store.create_thread("zero", "hello")
    t = agent.start("zero", t["id"], 4747)
    assert "Codex is not installed" in t["messages"][-1]["text"]


def test_claude_only_features_are_refused_with_a_reason(fake_codex):
    t = store.create_thread("zero", "hello")
    agent.start("zero", t["id"], 4747)
    _wait_idle("zero", t["id"])
    with pytest.raises(ValueError, match="needs Claude Code"):
        agent.compact("zero", t["id"], 4747)
    with pytest.raises(ValueError, match="needs Claude Code"):
        agent.regenerate("zero", t["id"], None, 4747)
    assert not agent.can("zero", "fork")
    from swim import branchoff
    assert not branchoff.copies(store.get_thread("zero", t["id"]), "zero")  # a sub-thread gets the brief


def test_a_thread_moved_to_another_runner_starts_a_new_conversation(fake_codex):
    t = store.create_thread("zero", "hello")
    store.update_thread("zero", t["id"], session_id="claude-session", runner="claude")
    agent.start("zero", t["id"], 4747)
    _wait_idle("zero", t["id"])
    call = _seen(fake_codex)[0]
    assert "resume" not in call["args"] and "now run on Codex" in call["stdin"]


def test_the_runner_is_picked_per_workspace_and_listed(home):
    assert settings.runner(store.workspace("zero")) == "claude"
    folder = home / "p"
    folder.mkdir()
    ws = store.add_workspace(folder, "P")
    store.update_workspace(ws["id"], {"runner": "codex"})
    assert settings.runner(store.workspace(ws["id"])) == "codex"
    with pytest.raises(ValueError):
        store.update_workspace(ws["id"], {"runner": "gemini"})
    assert {r["id"]: r["installed"] for r in runners.listing()} == {"claude": False, "codex": False}


# ------------------------------------------------- steps

def test_a_step_runs_on_codex_when_claude_code_is_not_there(fake_codex):
    import dspy

    class Echo(dspy.Signature):
        """Say it back."""
        text: str = dspy.InputField()
        said: str = dspy.OutputField()
    eng = steps.engine(store.workspace("zero"))
    assert isinstance(eng, steps.Codex)
    (fake_codex / "play").write_text("step")
    step = FIXTURES.parent.parent / "fixtures" / "codex" / "step.jsonl"
    assert step.exists()
    out = steps.run(Echo, store.workspace("zero"), text="hi")
    assert out.said == "hi there"
    args = _seen(fake_codex)[0]["args"]
    assert args[args.index("--sandbox") + 1] == "read-only" and "--ephemeral" in args
