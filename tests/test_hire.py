import shutil
from datetime import date, datetime, timedelta

import pytest

from swim import agent, agents, auth, clock, hire, records, store

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    monkeypatch.setattr(store, "now", lambda: "2026-11-14T12:00:00-05:00")  # made before the dates the tests fire, whatever today is
    store.init()
    return tmp_path


@pytest.fixture
def started(monkeypatch):
    out = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: out.append((wid, tid)))
    return out


def at(s: str) -> datetime:
    return records.when(s)


def test_an_agents_event_and_habits_go_with_it(home, started):
    # the next Sunday: a series fires none of the dates before it was made
    sun = date.today() + timedelta(days=6 - date.today().weekday() or 7)
    day, week = sun.isoformat(), (sun + timedelta(days=7)).isoformat()
    agents.create("zero", "Product owner", "Finds patterns")
    with pytest.raises(records.Refused, match="agent"):
        records.create("zero", "event", {"title": "x", "start": day, "agent": "nobody"})
    e = records.create("zero", "event", {"title": "Sunday thoughts", "start": f"{day}T10:00", "owner": "agent",
                                         "agent": "product-owner", "rrule": "FREQ=WEEKLY;BYDAY=SU", "note": "Write your thoughts."})
    records.create("zero", "habit", {"title": "Read merges", "when": "thread.merged", "do": "remind", "what": "x", "agent": "product-owner"}, by="Main")
    records.create("zero", "event", {"title": "Mine", "start": day})
    c = hire.clock("zero", "product-owner")
    assert [(x["title"], x["says"]) for x in c["events"]] == [("Sunday thoughts", "every Sunday at 10:00")]
    assert [h["on"] for h in c["habits"]] == [False]
    # with no thread, it fires into a new one with the agent, which the series keeps for its next dates
    assert clock.tick(at(f"{day}T10:00")) == 2  # with the owner's own event of the day
    tid = records.get("zero", "event", e["id"])["fields"]["thread"]
    assert store.get_thread("zero", tid)["agent_id"] == "product-owner"
    assert clock.tick(at(f"{week}T10:00")) == 1
    assert records.find("zero", "event", series=e["id"])[-1]["fields"]["thread"] == tid
    agents.delete("zero", "product-owner")
    assert [r["fields"]["title"] for r in records.find("zero", "event")] == ["Mine"]
    assert records.find("zero", "habit") == []


def test_hiring_opens_a_setup_thread_whose_model_is_for_its_first_turn_only(home, started):
    agents.create("zero", "Product owner", "Finds patterns", "Every Sunday, write your thoughts.")
    tid = hire.start("zero", "product-owner", 4747, "claude-opus-5-5")
    t = store.get_thread("zero", tid)
    assert started == [("zero", tid)] and t["title"] == "Set up Product owner"
    assert (t["agent_id"], t["model"], t["setup"]) == ("product-owner", "claude-opus-5-5", "product-owner")
    done = agent._finish("zero", tid, "I set a weekly event.\n\nDid: set up a Sunday event")
    t, m = done, done["messages"][-1]
    assert t["model"] == "" and "setup" not in t and m["setup"] == "product-owner"
    assert "Did:" not in m["text"]
    journal = (store.state_dir("zero") / "agents" / "product-owner" / "journal.md").read_text()
    assert "set up a Sunday event" in journal and tid in journal
    assert "journal.md" not in (m.get("learned") or [])
    # the next turn's journal line falls back on the thread's title
    agent._finish("zero", tid, "Done.")
    assert journal.count("\n") + 1 == len(agents.view("zero", "product-owner")["journal"].splitlines())


def test_the_agent_reads_its_scratchpad_journal_and_clock(home):
    a = agents.create("zero", "Scout", "Finds leads")
    (store.state_dir("zero") / "agents" / "scout" / "scratchpad.md").write_text("Leads cluster in Lyon.")
    hire.note("zero", "scout", "Listed ten leads", "t1")
    p = hire.prompt("zero", agents.get("zero", a["id"]))
    assert "Leads cluster in Lyon." in p and "Listed ten leads" in p and "Did:" in p and "(no event)" in p
