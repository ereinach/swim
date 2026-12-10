import shutil
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import auth, briefing, permissions, records, store

REAL_WHICH = shutil.which
H = {"X-Swim": "1"}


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


def _client():
    from swim.server import app
    return TestClient(app)


def _project(home):
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    asks = store.create_thread(wid, "Pricing page")
    store.add_message(wid, asks["id"], "Main", "agent", "Ready to publish.", extra={"confirm": {"action": "Publish the page", "detail": ""}})
    store.update_thread(wid, asks["id"], needs_you=True)
    done = store.create_thread(wid, "Fix the footer")
    store.add_message(wid, done["id"], "Main", "agent", "Fixed and merged.")
    works = store.create_thread(wid, "Write the docs")
    store.update_thread(wid, works["id"], run={"pid": 1}, activity="Editing README.md")
    old = store.create_thread(wid, "Old idea")
    store.add_message(wid, old["id"], "Main", "agent", "Done long ago.")
    store.update_thread(wid, old["id"], updated=(datetime.now().astimezone() - timedelta(days=5)).isoformat(timespec="seconds"))
    today = datetime.now().date()
    records.create(wid, "task", {"title": "Send the invoice", "due": today.isoformat()})
    records.create(wid, "task", {"title": "Far away", "due": (today + timedelta(days=60)).isoformat()})
    records.create(wid, "event", {"title": "Call Paul", "start": (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")})
    return wid, asks, done, works, old


def test_since_reads_a_day_a_moment_or_a_span_back():
    now = datetime(2026, 11, 22, 15, 30).astimezone()
    assert briefing.since_of("", now) == now.replace(hour=0, minute=0)
    assert briefing.since_of("24h", now) == now - timedelta(hours=24)
    assert briefing.since_of("3d", now) == now - timedelta(days=3)
    assert briefing.since_of("2026-11-20", now).day == 20
    with pytest.raises(ValueError):
        briefing.since_of("last week", now)


def test_the_briefing_says_what_runs_waits_and_finished_in_each_workspace(home):
    wid, asks, done, works, old = _project(home)
    b = _client().get("/api/briefing").json()
    w = next(x for x in b["workspaces"] if x["id"] == wid)
    assert [x["id"] for x in w["running"]] == [works["id"]] and w["running"][0]["activity"] == "Editing README.md"
    assert w["waiting"][0]["id"] == asks["id"] and w["waiting"][0]["asks"] == ["confirm: Publish the page"]
    assert w["waiting"][0]["ref"] == f"swim:thread/{wid}/{asks['id']}"
    assert [x["id"] for x in w["finished"]] == [done["id"]]  # the old one finished before today
    assert [x["title"] for x in w["tasks"]] == ["Send the invoice"]
    assert [x["title"] for x in w["events"]] == ["Call Paul"]
    assert "mail" not in w  # no mailbox ticked
    again = _client().get("/api/briefing", params={"since": "7d", "ws": wid}).json()
    assert [x["id"] for x in again["workspaces"]] == [wid]
    assert {x["id"] for x in again["workspaces"][0]["finished"]} == {done["id"], old["id"]}
    assert _client().get("/api/briefing", params={"ws": "nope"}).status_code == 404
    assert _client().get("/api/briefing", params={"since": "soon"}).status_code == 400


def test_an_approval_a_failed_check_and_archived_threads_with_their_entry(home):
    wid, asks, *_ = _project(home)
    t = store.create_thread(wid, "Deploy")
    store.update_thread(wid, t["id"], approvals=[{"id": "a1", "tool": "Bash", "input": {}}])
    c = store.create_thread(wid, "Tests")
    store.add_message(wid, c["id"], "Main", "agent", "One fails.", extra={"checks": [{"ok": False, "what": "pytest", "outcome": "1 failed"}]})
    gone = store.create_thread(wid, "Shipped the logo")
    store.update_thread(wid, gone["id"], archived=True)
    hist = store.state_dir(wid) / "history"
    hist.mkdir(parents=True, exist_ok=True)
    (hist / f"{gone['id']}.md").write_text(f"# Shipped the logo\n\n{store.now()} · thread `{gone['id']}` · 4 messages\n\nThe logo is in.\n")
    w = briefing.briefing(briefing.since_of(""), [wid])["workspaces"][0]
    waits = {x["id"]: x["asks"] for x in w["waiting"]}
    assert waits[t["id"]] == ["approval: Bash"] and waits[c["id"]] == ["checks failed"]
    assert [x["id"] for x in w["archived"]] == [gone["id"]] and "The logo is in." in w["archived"][0]["summary"]
    assert gone["id"] not in {x["id"] for x in w["finished"]}


def test_the_text_form_links_each_thread_and_an_agent_sees_its_own_workspace_only(home):
    wid, asks, *_ = _project(home)
    c = _client()
    text = c.get("/api/briefing", params={"format": "text"}).text
    assert f"[Pricing page](swim:thread/{wid}/{asks['id']}): confirm: Publish the page" in text
    assert "Send the invoice" in text and "Far away" not in text
    mine = store.create_thread(wid, "Mine")
    own = c.get("/api/briefing", headers={"X-Swim-Agent": permissions.badge(wid, mine["id"])}).json()
    assert [x["id"] for x in own["workspaces"]] == [wid]
    z = store.create_thread("zero", "What happened?")
    zero = c.get("/api/briefing", headers={"X-Swim-Agent": permissions.badge("zero", z["id"])}).json()
    assert {x["id"] for x in zero["workspaces"]} == {"zero", wid}


def test_zero_posts_in_a_project_thread_signed_as_itself(home, monkeypatch):
    from swim import agent
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: store.get_thread(wid, tid))
    wid, asks, *_ = _project(home)
    z = store.create_thread("zero", "Tell Lambi")
    c = _client()
    r = c.post(f"/api/ws/{wid}/threads/{asks['id']}/messages", json={"text": "Go ahead: Publish the page."},
               headers={**H, "X-Swim-Agent": permissions.badge("zero", z["id"])})
    assert r.status_code == 200 and r.json()["messages"][-1]["who"] == agent.FROM_ZERO
    other = store.add_workspace(home / "kiwi", "Kiwi")["id"]
    k = store.create_thread(other, "Kiwi's own")
    refused = c.post(f"/api/ws/{wid}/threads/{asks['id']}/messages", json={"text": "hi"},
                     headers={**H, "X-Swim-Agent": permissions.badge(other, k["id"])})
    assert refused.status_code == 403
    assert "Zero's agent" in agent._said(wid, store.get_thread(wid, asks["id"])["messages"][-1])


def test_zero_is_told_about_the_briefing(home):
    from swim import agent
    assert "/api/briefing" in agent.projects("zero") and agent.projects("lambi") == ""


def test_a_thread_zero_starts_is_kept_in_its_project_and_shown_in_zero_too(home, monkeypatch):
    """Zero delegates: the thread lives in the project and nowhere else; Zero lists it under the thread it came from,
    shows how it goes as a card, and what the owner sends from Zero's view is marked so."""
    from swim import agent
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: store.get_thread(wid, tid))
    wid, asks, *_ = _project(home)
    z = store.create_thread("zero", "Fix the swipe")
    c = _client()
    badge = {**H, "X-Swim-Agent": permissions.badge("zero", z["id"])}
    made = c.post(f"/api/ws/{wid}/threads", json={"text": "Fix swipe-to-archive\nThe brief.", "origin": z["id"]}, headers=badge).json()
    assert made["messages"][0]["who"] == agent.FROM_ZERO and made["origin_thread"]["id"] == z["id"]
    # kept once, in the project: its own list has it, as any other thread
    assert made["id"] in [t["id"] for t in c.get(f"/api/ws/{wid}/threads").json()]
    assert not (store.state_dir("zero") / "threads" / f"{made['id']}.json").exists()
    # Zero's list shows it too, under the thread it came from, saying where it is
    row = next(t for t in c.get("/api/ws/zero/threads").json() if t["id"] == made["id"])
    assert row["parent"] == z["id"] and row["across"]["workspace"] == wid
    assert all("across" not in t for t in c.get(f"/api/ws/{wid}/threads").json())
    # Zero's thread carries its card: where, who it is with, how it goes
    card = c.get(f"/api/ws/zero/threads/{z['id']}").json()["started"][0]
    assert (card["workspace"], card["id"], card["title"]) == (wid, made["id"], "Fix swipe-to-archive") and card["who"] and "running" in card
    # the owner answers from Zero's view: their own words, marked as sent through Zero
    said = c.post(f"/api/ws/{wid}/threads/{made['id']}/messages", json={"text": "Yes, go.", "via": "zero"}, headers=H).json()["messages"][-1]
    assert (said["who"], said["via"]) == ("You", "zero")
    # the mark is for such a thread only, and never an agent's to set
    plain = c.post(f"/api/ws/{wid}/threads/{asks['id']}/messages", json={"text": "ok", "via": "zero"}, headers=H).json()["messages"][-1]
    assert "via" not in plain
    posted = c.post(f"/api/ws/{wid}/threads/{made['id']}/messages", json={"text": "For the owner.", "via": "zero"}, headers=badge).json()["messages"][-1]
    assert posted["who"] == agent.FROM_ZERO and "via" not in posted
    # archived there, it leaves Zero's list
    store.update_thread(wid, made["id"], archived=True)
    assert made["id"] not in [t["id"] for t in c.get("/api/ws/zero/threads").json()]
    assert made["id"] in [t["id"] for t in c.get("/api/ws/zero/threads", params={"archived": True}).json()]
