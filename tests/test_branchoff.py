import shutil
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from swim import agent, auth, branchoff, store

H = {"X-Swim": "1"}
REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command: it would be a real, billed call
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    return tmp_path


def _repo(home):
    root = home / "lambi"
    root.mkdir()
    (root / "app.txt").write_text("v1\n")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "First"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    return store.add_workspace(root, "Lambi")["id"]


def test_copies_only_a_small_conversation_at_rest():
    assert branchoff.copies({"session_id": "s", "context": {"used": 7000, "window": 100000}})
    assert not branchoff.copies({"session_id": "s", "context": {"used": 8000, "window": 100000}})  # 8 %: compacted
    assert not branchoff.copies({"session_id": None, "context": None})  # no conversation to copy
    assert not branchoff.copies({"session_id": "s", "run": {"pid": 1}, "context": None})  # working: half written


def test_branch_off_compacts_a_long_thread_and_starts_with_the_message(home, monkeypatch):
    wid = _repo(home)
    started = []
    monkeypatch.setattr(agent, "start", lambda w, tid, port: started.append(tid) or store.get_thread(w, tid))
    monkeypatch.setattr(branchoff, "compact", lambda w, t: f"Brief of {t['title']}")
    p = store.create_thread(wid, "Pricing page")
    store.update_thread(wid, p["id"], session_id="s-1", context={"used": 50000, "window": 200000})
    from swim import server
    with TestClient(server.app) as client:
        n = client.post(f"/api/ws/{wid}/threads/{p['id']}/branch", json={"text": "Now the FAQ"}, headers=H).json()
    assert n["parent"] == p["id"] and n["messages"][0]["text"] == "Now the FAQ" and n["messages"][0]["who"] == "You"
    end = time.time() + 5
    while time.time() < end and n["id"] not in started:
        time.sleep(0.05)
    t = store.get_thread(wid, n["id"])
    assert started[-1] == n["id"] and not t["carrying"] and t["forked"] is None
    assert t["carried"] == {"thread": p["id"], "title": "Pricing page", "messages": 1, "brief": "Brief of Pricing page"}
    prompt = agent.system_prompt(store.workspace(wid), 4747, t, cwd=home)
    assert "Brief of Pricing page" in prompt and f"swim:thread/{wid}/{p['id']}#1-1" in prompt


def test_branch_off_forks_a_short_thread(home, monkeypatch):
    wid = _repo(home)
    monkeypatch.setattr(agent, "start", lambda w, tid, port: store.get_thread(w, tid))
    p = store.create_thread(wid, "Small one")
    store.update_thread(wid, p["id"], session_id="s-1", context={"used": 1000, "window": 200000})
    n = branchoff.branch_off(wid, p["id"], "Next step", [], 4747)
    assert n["parent"] == p["id"] and "forked" not in n and not n.get("carrying")  # its first turn forks the parent's


def test_a_thread_carrying_waits(home, monkeypatch):
    wid = _repo(home)
    t = store.create_thread(wid, "Waits")
    store.update_thread(wid, t["id"], carrying=True)
    assert not agent.running(agent.start(wid, t["id"], 4747))
