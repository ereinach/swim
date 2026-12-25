"""Threads where only agents talk: started in the background, reports signed by the agent, out of the owner's lists
until they need the owner (store.quiet)."""
import shutil

import pytest
from fastapi.testclient import TestClient

from swim import agent, auth, clock, permissions, records, store

REAL_WHICH = shutil.which
H = {"X-Swim": "1"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: store.get_thread(wid, tid))
    monkeypatch.setattr(agent, "start_soon", lambda wid, tid, port: None)
    store.init()
    return tmp_path


def _client():
    from swim.server import app
    return TestClient(app)


def _as(wid, tid):
    return {**H, "X-Swim-Agent": permissions.badge(wid, tid)}


def test_a_thread_an_agent_starts_is_in_the_background_signed_with_its_name(home):
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    main = store.create_thread(wid, "Keep an eye on the subscriptions")
    c = _client()
    sub = c.post(f"/api/ws/{wid}/threads", json={"text": "Weekly check\nLook at the renewals.", "parent": main["id"]}, headers=_as(wid, main["id"])).json()
    first = sub["messages"][0]
    assert sub["background"] is True and first["who"] == agent.who(main) and first["from_thread"] == main["id"]
    assert "not from the owner" in agent._said(wid, first)
    owners = c.post(f"/api/ws/{wid}/threads", json={"text": "Mine"}, headers=H).json()
    assert not owners.get("background") and owners["messages"][0]["who"] == "You"
    shown = c.post(f"/api/ws/{wid}/threads", json={"text": "Follow me", "background": False}, headers=_as(wid, main["id"])).json()
    assert not shown.get("background")


def test_a_report_to_the_parent_is_signed_by_the_agent_and_never_as_the_owner(home):
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    main = store.create_thread(wid, "Subscriptions")
    sub = store.create_thread(wid, "Weekly check", parent=main["id"], background=True)
    c = _client()
    t = c.post(f"/api/ws/{wid}/threads/{main['id']}/messages", json={"text": "Nothing renews this week."}, headers=_as(wid, sub["id"])).json()
    m = t["messages"][-1]
    assert m["who"] == agent.who(sub) and m["from_thread"] == sub["id"] and m["who"] != "You"
    assert "Weekly check" in agent._said(wid, m)
    t = c.post(f"/api/ws/{wid}/threads/{main['id']}/messages", json={"text": "From me"}, headers=H).json()
    assert t["messages"][-1]["who"] == "You" and "from_thread" not in t["messages"][-1]


def test_a_quiet_background_thread_counts_nowhere_until_it_needs_the_owner(home):
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    bg = store.create_thread(wid, "Weekly check", background=True)
    store.add_message(wid, bg["id"], "Main", "agent", "All fine.")
    store.update_thread(wid, bg["id"], unread=True)
    assert store.quiet(store.get_thread(wid, bg["id"]))
    c = _client()
    entry = lambda: next(w for w in c.get("/api/state").json()["workspaces"] if w["id"] == wid)
    assert entry()["unread"] == 0 and entry()["open"] == 0
    row = next(r for r in c.get(f"/api/ws/{wid}/threads").json() if r["id"] == bg["id"])
    assert row["background"] is True  # the page lists it under its parent (inbox.js threadFamilies)
    store.update_thread(wid, bg["id"], needs_you=True, why="waiting")  # a renewal needs a yes
    assert not store.quiet(store.get_thread(wid, bg["id"]))
    assert entry()["unread"] == 1


def test_a_turn_only_agents_asked_for_does_not_call_the_owner(home):
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    main = store.create_thread(wid, "Subscriptions")
    store.add_message(wid, main["id"], "Main", "agent", "Set up.")
    store.update_thread(wid, main["id"], unread=False)
    sub = store.create_thread(wid, "Weekly check", parent=main["id"], background=True)
    t = store.add_message(wid, main["id"], "Main", "user", "Nothing renews.", pending=True, extra={"from_thread": sub["id"]})
    store.update_thread(wid, main["id"], run={"sent": [len(t["messages"]) - 1]})
    agent._finish(wid, main["id"], "Noted.")
    assert store.get_thread(wid, main["id"])["unread"] is False
    t = store.add_message(wid, main["id"], "You", "user", "And?", pending=True)
    store.update_thread(wid, main["id"], run={"sent": [len(t["messages"]) - 1]})
    agent._finish(wid, main["id"], "Here.")
    assert store.get_thread(wid, main["id"])["unread"] is True


def test_the_clock_opens_a_background_thread_for_an_agents_event(home):
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    r = records.create(wid, "event", {"title": "Check the renewals", "start": "2026-12-01T09:00", "owner": "agent", "note": "Look."}, by="Main")
    tid = clock._home(wid, r, "Check the renewals")
    assert store.get_thread(wid, tid)["background"] is True
