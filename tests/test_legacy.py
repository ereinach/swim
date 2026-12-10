"""Swim was called Swarmy (swim/legacy.py): the old names still answer, and the move from the old places to the new."""
import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from swim import legacy

ROOT = Path(__file__).resolve().parent.parent


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, capture_output=True,
                          text=True, check=True).stdout


def test_old_environment_names_are_read(monkeypatch):
    env = {"SWARMY_URL": "http://x", "SWIM_HOME": "/new", "SWARMY_HOME": "/old"}
    legacy.alias_env(env)
    assert env["SWIM_URL"] == "http://x" and env["SWIM_HOME"] == "/new"  # a new name set wins
    assert legacy.old_env({"SWIM_AGENT": "a", "PATH": "p"}) == {"SWIM_AGENT": "a", "SWARMY_AGENT": "a", "PATH": "p"}


def test_old_headers_still_get_in(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    from swim import auth, store, server
    monkeypatch.setattr(auth, "peek", lambda: None)
    store.init()
    with TestClient(server.app) as client:
        assert client.post("/api/ws/zero/tasks", json={}).status_code == 403
        old = client.post("/api/restart-not-a-route", headers={"X-Swarmy": "1"})  # through the guard: 404, not 403
        assert old.status_code in (404, 405)
        assert client.get("/api/state", headers={"X-Swarmy-Agent": "nobody"}).json()["detail"] == "unknown agent"


def test_pointers_written_before_are_read():
    from swim import sources
    assert sources.cited("see [a](swarmy:thread/x/1#2) and [b](swim:doc/x/a.md)") == ["swarmy:thread/x/1#2", "swim:doc/x/a.md"]


def test_the_move(tmp_path, monkeypatch):
    home = tmp_path / "me"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("SWIM_HOME", raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    old = home / ".swarmy"
    (old / "zero" / ".swarmy" / "threads").mkdir(parents=True)
    project = tmp_path / "Local Sites" / "swarmy"  # a folder that keeps the old name: its own, never renamed
    state = project / ".swarmy"
    (state / "knowledge" / "index").mkdir(parents=True)
    (state / "threads").mkdir()
    (old / "config.json").write_text(json.dumps({"workspaces": [
        {"id": "zero", "path": str(old / "zero")}, {"id": "lambi", "path": str(project)}]}))
    git(tmp_path, "init", "-q", "-b", "main", str(project))
    (project / "a.txt").write_text("a")
    git(project, "add", "a.txt")
    git(project, "commit", "-qm", "a")
    (project / ".git" / "info" / "exclude").write_text(".swarmy/\n")
    git(project, "branch", "swarmy/t1")
    git(project, "worktree", "add", "-q", str(state / "worktrees" / "t1"), "swarmy/t1")
    (state / "threads" / "t1.json").write_text(json.dumps(
        {"id": "t1", "branch": "swarmy/t1", "dir": str(state / "worktrees" / "t1"),
         "messages": [{"text": "see [it](swarmy:thread/lambi/t0#2), the file swarmy/web/app.js"}]}, indent=2))
    (state / "knowledge" / "index" / "x.md").write_text("- a call → [1-2](swarmy:call/abc#1-2)\n")
    projects = home / ".claude" / "projects"
    conv = projects / (legacy.dashed(str(state / "worktrees" / "t1")))
    zero_conv = projects / legacy.dashed(str(old / "zero"))
    conv.mkdir(parents=True)
    zero_conv.mkdir()
    (conv / "s.jsonl").write_text("{}")

    said = legacy.migrate(force=True)
    new = home / ".swim"
    assert said and new.is_dir() and old.is_symlink() and old.resolve() == new.resolve()
    config = json.loads((new / "config.json").read_text())
    assert [w["path"] for w in config["workspaces"]] == [str(new / "zero"), str(project)]
    assert (new / "zero" / ".swim" / "threads").is_dir()
    assert (project / ".swim").is_dir() and (project / ".swarmy").is_symlink()
    t = json.loads((project / ".swim" / "threads" / "t1.json").read_text())
    assert t["branch"] == "swim/t1" and t["dir"] == str(project / ".swim" / "worktrees" / "t1")
    assert t["messages"][0]["text"] == "see [it](swim:thread/lambi/t0#2), the file swarmy/web/app.js"
    assert "swim:call/abc#1-2" in (project / ".swim" / "knowledge" / "index" / "x.md").read_text()
    assert git(project, "branch", "--list", "swim/*").split() == ["+", "swim/t1"]
    assert git(project / ".swim" / "worktrees" / "t1", "rev-parse", "--abbrev-ref", "HEAD").strip() == "swim/t1"
    assert ".swim/" in (project / ".git" / "info" / "exclude").read_text().split()
    assert git(project, "status", "--porcelain") == ""  # the link at the old place is ignored too
    moved = projects / legacy.dashed(str(project / ".swim" / "worktrees" / "t1"))
    assert (moved / "s.jsonl").exists() and conv.is_symlink()
    assert (projects / legacy.dashed(str(new / "zero"))).is_dir()

    assert legacy.migrate(force=True) == []  # twice is safe
    assert legacy.tidy(working=True) == 0 and old.is_symlink()
    assert legacy.tidy(working=False) >= 3 and not old.exists() and not (project / ".swarmy").exists()
    assert not conv.exists() and moved.is_dir()


def test_the_rename_script(tmp_path):
    repo = tmp_path / "branch"
    (repo / "swarmy").mkdir(parents=True)
    (repo / "swarmy" / "server.py").write_text('NAME = "Swarmy"\nOLD = "swarmy"  # legacy-name\n')
    (repo / "tests").mkdir()
    (repo / "tests" / "test_swarmy.py").write_text("SWARMY_HOME = 1\n")
    git(tmp_path, "init", "-q", str(repo))
    git(repo, "add", ".")
    script = ROOT / "scripts" / "rename-to-swim.py"
    for _ in range(2):  # twice is safe
        subprocess.run([sys.executable, str(script)], cwd=repo, check=True, capture_output=True)
    assert (repo / "swim" / "server.py").read_text() == 'NAME = "Swim"\nOLD = "swarmy"  # legacy-name\n'
    assert (repo / "tests" / "test_swim.py").read_text() == "SWIM_HOME = 1\n"
    assert not (repo / "swarmy").exists()


def test_the_gate_reads_commands_written_with_the_old_names():
    sys.path.insert(0, str(ROOT / "swim"))
    import gate
    assert gate._renamed("""curl -H 'X-Swarmy: 1' "$SWARMY_URL/x" ${SWARMY_WS}""") == """curl -H 'X-Swim: 1' "$SWIM_URL/x" ${SWIM_WS}"""  # legacy-name
