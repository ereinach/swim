import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from swim import agent, auth, setup, store, terminal

REAL_WHICH = shutil.which
H = {"X-Swim": "1"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)  # never ask the real claude command
    # nor run it: a thread left pending would start a real, billed agent
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    store.init()
    return tmp_path


def _until(done, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        if done():
            return
        time.sleep(0.05)
    raise AssertionError("still waiting")


def test_parse_launch():
    text = ("It runs on Docker.\n\n```launch\nStart\n- wait: docker compose up -d --wait\n- wait, folder: supabase start\n"
            "- wait: until docker compose exec -T db pg_isready; do sleep 1; done\n- `pnpm dev`\n**Tests:**\n- pnpm test --watch\nOld\n```\nGo?")
    body, buttons = terminal.parse_launch(text)
    assert body == "It runs on Docker.\n\n\nGo?"
    assert buttons == [
        {"name": "Start", "steps": [
            {"command": "docker compose up -d --wait", "wait": True, "folder": True},  # Docker exists once
            {"command": "supabase start", "wait": True, "folder": True},
            {"command": "until docker compose exec -T db pg_isready; do sleep 1; done", "wait": True, "folder": True},
            {"command": "pnpm dev", "wait": False, "folder": False}]},
        {"name": "Tests", "steps": [{"command": "pnpm test --watch", "wait": False, "folder": False}]},
        {"name": "Old", "steps": []}]  # no steps: the button is removed
    assert terminal.parse_launch("```launch\n- make dev\n```")[1][0]["name"] == "Start"
    assert terminal.parse_launch("No buttons here") == ("No buttons here", None)


def test_main_sets_the_launch_buttons_in_a_reply(home):
    project = home / "site"
    project.mkdir()
    (project / "package.json").write_text('{"scripts": {"dev": "vite"}}')
    wid = store.add_workspace(project, "Site")["id"]
    assert [s["command"] for s in terminal.shortcuts(store.workspace(wid))] == ["npm run dev"]  # Swim's guess
    told = agent.system_prompt(store.workspace(wid), 4747)  # Main is told what the owner sees
    assert "Buttons now: none. Swim's guesses, shown beside them: dev (npm run dev).\n" in told
    t = store.create_thread(wid, "set it up")
    agent._finish(wid, t["id"], "A Vite site.\n```launch\nStart\n- wait: docker compose up -d --wait\n- npm run dev\nTests\n- npm test\n```")
    assert store.get_thread(wid, t["id"])["messages"][-1]["text"] == "A Vite site."
    start, tests = terminal.shortcuts(store.workspace(wid))  # the guesses are gone: Start covers them
    assert (start["name"], start["command"], start["by"]) == ("Start", "docker compose up -d --wait\nnpm run dev", "Sitey")
    assert [(s["command"], s["wait"], s["folder"]) for s in start["steps"]] == [
        ("docker compose up -d --wait", True, True), ("npm run dev", False, False)]
    assert (tests["command"], tests["folder"]) == ("npm test", False) and "steps" not in tests
    told = agent.system_prompt(store.workspace(wid), 4747)
    assert "Buttons now: Start (docker compose up -d --wait, npm run dev); Tests (npm test).\n" in told
    assert "shown beside them:" not in told
    # and how a launch behaves, who changes a button, and what the setup is
    for known in ("safe to run twice", "A restart of Swim also ends a launch", "changes only through you",
                  '"Set up from the folder"', "`project.md`"):
        assert known in told
    assert "/setup" not in told and f'"$SWIM_URL/api/ws/<project id>/setup"' in agent.system_prompt(store.workspace("zero"), 4747)
    # a name in use replaces the button, whatever its case; a name with no steps removes it
    agent._finish(wid, t["id"], "```launch\nstart\n- npm run dev\nTests\n```")
    assert [(s["name"], s["command"]) for s in terminal.shortcuts(store.workspace(wid))] == [("start", "npm run dev")]
    assert store.get_thread(wid, t["id"])["messages"][-1]["text"] == "Launch buttons updated."


def test_a_launch_starts_its_steps_in_order(home):
    root = Path(store.workspace("zero")["path"])
    step = lambda command, wait=False: {"command": command, "wait": wait, "folder": False}
    cut = terminal.set_buttons("zero", [{"name": "Start", "steps": [
        step("sleep 0.3; echo ready > one.txt", wait=True),
        step("cat one.txt > two.txt; sleep 30 & wait"),
        step("echo $SWIM_FOLDER > three.txt")]}])[0]
    first = terminal.launch("zero", cut["command"])
    assert (first["launch"], first["command"]) == ("Start", "sleep 0.3; echo ready > one.txt")
    assert terminal.launch("zero", cut["command"])["id"] == first["id"]  # clicked twice: it is on its way
    written = lambda name: (root / name).exists() and (root / name).read_text()
    _until(lambda: written("three.txt") and written("two.txt"))  # steps two and three start together
    assert (root / "two.txt").read_text() == "ready\n"  # the second step waited for the first
    assert (root / "three.txt").read_text().strip() == str(root)
    terms = {t["command"]: t for t in terminal.listing("zero")}
    assert "sleep 0.3; echo ready > one.txt" not in terms  # a step that ended well is forgotten
    server = terms["cat one.txt > two.txt; sleep 30 & wait"]
    assert server["running"] and server["launch"] == "Start"  # the others are left running
    terminal.stop("zero", server["id"])
    # a step that fails ends the launch there, and keeps its output
    terminal.set_buttons("zero", [{"name": "Broken", "steps": [step("echo no; exit 3", wait=True), step("touch never.txt")]}])
    first = terminal.launch("zero", "echo no; exit 3\ntouch never.txt")
    _until(lambda: not terminal._going)
    assert terminal.get("zero", first["id"])["code"] == 3 and terminal.output("zero", first["id"]) == "no\n"
    assert not (root / "never.txt").exists()


def test_adding_a_folder_that_holds_a_project_starts_its_setup(home, monkeypatch):
    from swim import server
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append((wid, tid)))
    project = home / "lambi"
    (project / "api").mkdir(parents=True)
    (project / "node_modules").mkdir()
    for name in ("README.md", "docker-compose.yml", "notes.txt", "api/pyproject.toml", "node_modules/package.json"):
        (project / name).write_text("")
    assert setup.found(project) == ["README.md", "docker-compose.yml", "api/pyproject.toml"]
    with TestClient(server.app) as client:
        ws = client.post("/api/workspaces", json={"path": str(project)}, headers=H).json()
        t = store.get_thread(ws["id"], ws["setup"])
        assert started == [(ws["id"], t["id"])] and t["title"] == "Set up this workspace"
        asked = t["messages"][0]
        assert asked["who"] == "Swim" and asked["pending"] and "\n- api/pyproject.toml\n" in asked["text"]
        # the same folder again, and a folder that holds nothing, are not set up
        assert client.post("/api/workspaces", json={"path": str(project)}, headers=H).json()["setup"] is None
        assert client.post("/api/workspaces", json={"path": str(home / "new")}, headers=H).json()["setup"] is None
        assert len(started) == 1
        # the owner can ask for it again
        again = client.post(f"/api/ws/{ws['id']}/setup", headers=H).json()["thread"]
        assert started[1] == (ws["id"], again) and len(store.list_threads(ws["id"])) == 2
        # and start what Main set
        terminal.set_buttons(ws["id"], [{"name": "Start", "steps": [{"command": "echo up", "wait": False, "folder": False}]}], by="Main")
        term = client.post(f"/api/ws/{ws['id']}/launch", json={"command": "echo up"}, headers=H).json()
        assert (term["name"], term["launch"], term["cwd"]) == ("Start", "Start", str(project.resolve()))
        assert client.post(f"/api/ws/{ws['id']}/launch", json={"command": "nope"}, headers=H).status_code == 404
