"""confine.py: agents in their own slice on a server, as they are elsewhere."""
import subprocess

from swim import confine


def test_no_slice_runs_as_it_is(monkeypatch):
    monkeypatch.setattr(confine, "SLICE", "")
    assert confine.wrap(["claude", "-p"], "w/t") == ["claude", "-p"]


def test_slice_wraps_with_systemd_run(monkeypatch):
    monkeypatch.setattr(confine, "SLICE", "swim-agents.slice")
    monkeypatch.setattr(confine, "_checked", {"ok": True, "at": 0.0})
    assert confine.wrap(["claude", "-p"], "w/t") == [
        "systemd-run", "--user", "--scope", "--quiet", "--collect", "--slice=swim-agents.slice",
        "--description=Swim: w/t", "--", "env", "-u", "SWIM_SLICE", "claude", "-p"]


def test_unusable_slice_runs_as_it_is_and_tries_again_later(monkeypatch):
    monkeypatch.setattr(confine, "SLICE", "swim-agents.slice")
    monkeypatch.setattr(confine, "_checked", {"ok": None, "at": 0.0})
    monkeypatch.setattr(confine.shutil, "which", lambda _: "/usr/bin/systemd-run")
    calls = []

    def fails(cmd, **kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1)
    monkeypatch.setattr(confine.subprocess, "run", fails)
    assert confine.wrap(["sh"]) == ["sh"]
    assert confine.wrap(["sh"]) == ["sh"]
    assert len(calls) == 1  # not asked again within RETRY
    monkeypatch.setattr(confine, "RETRY", 0)
    confine.wrap(["sh"])
    assert len(calls) == 2


def test_a_restart_keeps_the_slice_and_an_agent_does_not_inherit_it(monkeypatch):
    """Restart Swim is an os.execv with Swim's environment: the slice must still be named there. What runs in the slice
    has it taken out by `env -u`, which keeps the PID (it execs the command)."""
    import importlib
    import os
    monkeypatch.setenv("SWIM_SLICE", "swim-agents.slice")
    fresh = importlib.reload(confine)
    try:
        assert fresh.SLICE == "swim-agents.slice" and os.environ["SWIM_SLICE"] == "swim-agents.slice"
        monkeypatch.setattr(fresh, "_checked", {"ok": True, "at": 0.0})
        cmd = fresh.wrap(["sh", "-c", "echo ${SWIM_SLICE:-none}"])
        out = subprocess.run(cmd[cmd.index("env"):], capture_output=True, text=True, env={**os.environ}).stdout.split()
        assert out[0] == "none"  # the `env -u … cmd` part alone: taken out, whoever runs it
    finally:
        monkeypatch.delenv("SWIM_SLICE")
        importlib.reload(confine)
