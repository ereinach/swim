import shutil
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import agent, auth, noctambulist, people, store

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
    (tmp_path / "shop").mkdir()
    store.add_workspace(tmp_path / "shop", "Shop", wid="shop")
    return tmp_path


def _resolved(title, days, **changes):
    """A thread its agent said was finished, `days` ago."""
    t = store.create_thread("shop", title)
    store.add_message("shop", t["id"], "Main", "agent", "Done.")
    t = store.get_thread("shop", t["id"])
    then = (datetime.now().astimezone() - timedelta(days=days)).isoformat(timespec="seconds")
    return store.update_thread("shop", t["id"], messages=[{**m, "pending": False} for m in t["messages"]],
                               updated=then, suggest_archive="It is done.", **changes)


def test_resolved_threads_are_archived_after_a_week_and_the_rest_left(home, monkeypatch):
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append(tid))
    old = _resolved("Old and done", 8)
    young = _resolved("Done yesterday", 1)
    waits = _resolved("Waits on the owner", 8, needs_you=True)
    kept = _resolved("Kept", 8)
    noctambulist.keep("shop", kept["id"])
    held = _resolved("Not merged", 8)
    monkeypatch.setattr(store, "unmerged", lambda wid, ts: {t["id"] for t in ts if t["id"] == held["id"]})

    assert noctambulist.archives_in(store.get_thread("shop", young["id"])) == 6
    assert noctambulist.archives_in(store.get_thread("shop", kept["id"])) is None
    tid = noctambulist.check("shop", 4747)
    assert store.get_thread("shop", old["id"])["archived"]
    assert not any(store.get_thread("shop", t["id"])["archived"] for t in (young, waits, kept, held))
    night = store.get_thread("shop", tid)["messages"][-1]["text"]
    assert "Archived tonight: Old and done" in night and "Left, its work is not merged: Not merged" in night
    assert store.get_thread("shop", tid)["title"] == "Noctambulist" and started == [tid]

    # the thread whose work is not merged is told once; a new message lifts a Keep
    store.update_thread("shop", tid, messages=[{**m, "pending": False} for m in store.get_thread("shop", tid)["messages"]])
    assert noctambulist.check("shop", 4747) is None
    store.add_message("shop", kept["id"], "Main", "agent", "One more thing done.")
    assert noctambulist.archives_in(store.get_thread("shop", kept["id"])) == noctambulist.AFTER


def test_the_backlog_and_people_sections_come_where_they_are_on(home, monkeypatch):
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: None)
    new = {"threads": [], "more": 0, "docs": [], "uploads": []}
    text = noctambulist.brief("shop", new, [], False, "2026-12-09")
    assert "## Backlog" not in text and "## People" not in text
    store.update_workspace("shop", {"panels": ["tasks"], "people": True})
    text = noctambulist.brief("shop", new, [], False, "2026-12-09", backlog=noctambulist.backlog_on("shop"))
    assert "## Backlog" in text and "Never delete a task" in text and "## People" in text

    people.create({"name": "Jane Park", "emails": ["jane@example.com"]})
    people.create({"name": "Jane Park", "emails": ["jk@example.com"]}, force=True)
    tid = noctambulist.check("zero", 4747)
    assert "These may be one person" in store.get_thread("zero", tid)["messages"][-1]["text"]
    store.update_thread("zero", tid, messages=[{**m, "pending": False} for m in store.get_thread("zero", tid)["messages"]])
    assert noctambulist.check("zero", 4747) is None  # a pair is told once


def test_the_owner_keeps_a_thread_and_an_agent_cannot(home):
    from swim import permissions
    from swim.server import app
    t = _resolved("Almost", 5)
    c, h = TestClient(app), {"X-Swim": "1"}
    row = next(r for r in c.get("/api/ws/shop/threads", headers=h).json() if r["id"] == t["id"])
    assert row["archives_in"] == 2
    agent_h = {**h, "X-Swim-Agent": permissions.badge("shop", t["id"])}
    assert c.post(f"/api/ws/shop/threads/{t['id']}/keep", headers=agent_h).status_code == 403
    assert c.post(f"/api/ws/shop/threads/{t['id']}/keep", headers=h).json()["archives_in"] is None
