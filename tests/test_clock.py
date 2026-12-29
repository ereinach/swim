import shutil
from datetime import datetime, timedelta

import pytest

from swim import agent, auth, clock, records, store

H = {"X-Swim": "1"}
REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    store.init()
    return tmp_path


def at(s: str) -> datetime:
    return records.when(s)


def test_a_task_has_a_due_day(home):
    t = records.create("zero", "task", {"title": "Send the deck", "due": "2026-11-20"})
    assert t["fields"]["due"] == "2026-11-20"
    with pytest.raises(records.Refused, match="due"):
        records.create("zero", "task", {"title": "Send the deck", "due": "next friday"})


def test_an_event_is_a_record_that_must_make_sense(home):
    e = records.create("zero", "event", {"title": "Call Paul", "start": "2026-11-14T10:00"})
    assert e["fields"]["owner"] == "you" and e["fields"]["alert"] == 0 and e["fields"]["done"] is False
    for fields, why in [({"title": "Call Paul", "start": "Thursday"}, "a time is written"),
                        ({"title": "Call Paul", "start": "2026-11-14T10:00", "end": "2026-11-14T09:00"}, "ends after"),
                        ({"title": "Call Paul", "start": "2026-11-14T10:00", "alert": -5}, "alert"),
                        ({"title": "Call Paul", "start": "2026-11-14T10:00", "owner": "paul"}, "owner")]:
        with pytest.raises(records.Refused, match=why):
            records.create("zero", "event", fields)


def test_an_owners_alert_fires_once_and_waits_for_an_answer(home):
    t = store.create_thread("zero", "Prepare the call")
    e = records.create("zero", "event", {"title": "Call Paul", "start": "2026-11-14T10:00", "alert": 15, "thread": t["id"]})
    assert clock.tick(at("2026-11-14T09:44")) == 0
    assert clock.tick(at("2026-11-14T09:45")) == 1
    assert clock.tick(at("2026-11-14T09:46")) == 0  # once
    [a] = clock.alerts()
    assert a["id"] == e["id"] and a["title"] == "Call Paul" and not a["late"]
    assert store.get_thread("zero", t["id"])["needs_you"]
    clock.answer("zero", e["id"], "seen")
    assert clock.alerts() == []


def test_a_snoozed_alert_comes_back_and_done_ends_it(home, monkeypatch):
    now = datetime.now().astimezone()
    e = records.create("zero", "event", {"title": "Water the plants", "start": now.strftime("%Y-%m-%dT%H:%M")})
    assert clock.tick(now + timedelta(minutes=1)) == 1
    clock.answer("zero", e["id"], "snooze", 10)
    assert clock.alerts() == []
    clock.tick(datetime.now().astimezone() + timedelta(minutes=11))
    assert [a["id"] for a in clock.alerts()] == [e["id"]]
    clock.answer("zero", e["id"], "done")
    assert clock.alerts() == [] and records.get("zero", "event", e["id"])["fields"]["done"]


def test_moving_an_event_makes_it_due_again(home):
    e = records.create("zero", "event", {"title": "Call Paul", "start": "2026-11-14T10:00"})
    clock.tick(at("2026-11-14T10:00"))
    clock.answer("zero", e["id"], "seen")
    records.update("zero", "event", e["id"], {"start": "2026-11-15T10:00"})
    assert clock.tick(at("2026-11-14T12:00")) == 0
    assert clock.tick(at("2026-11-15T10:00")) == 1


def test_missed_while_asleep_fires_late_but_not_when_days_old(home):
    records.create("zero", "event", {"title": "Call Paul", "start": "2026-11-14T10:00"})
    records.create("zero", "event", {"title": "Old meeting", "start": "2026-11-01T10:00"})
    records.create("zero", "event", {"title": "Just shown", "start": "2026-11-14T08:00", "alert": None})
    assert clock.tick(at("2026-11-14T12:00")) == 1
    [a] = clock.alerts()
    assert a["title"] == "Call Paul" and a["late"]


def test_an_agents_event_comes_back_to_it_in_its_thread(home, monkeypatch):
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append(tid))
    t = store.create_thread("zero", "Watch the client")
    records.create("zero", "event", {"title": "Has the client answered?", "start": "2026-11-14T10:00",
                                     "owner": "agent", "note": "Check the inbox; tell the owner if not.", "thread": t["id"]})
    assert clock.tick(at("2026-11-14T10:00")) == 1
    m = store.get_thread("zero", t["id"])["messages"][-1]
    assert m["who"] == clock.WHO and m["pending"] and "Check the inbox" in m["text"]
    assert started == [t["id"]] and clock.alerts() == []  # not the owner's


def test_an_agents_event_with_no_thread_starts_one(home, monkeypatch):
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: None)
    e = records.create("zero", "event", {"title": "Recheck the build", "start": "2026-11-14T10:00", "owner": "agent"})
    clock.tick(at("2026-11-14T10:05"))
    tid = records.get("zero", "event", e["id"])["fields"]["thread"]
    assert tid and "Recheck the build" in store.get_thread("zero", tid)["messages"][0]["text"]


def test_alerts_api(home):
    from fastapi.testclient import TestClient
    from swim import server
    with TestClient(server.app) as c:
        r = c.post("/api/ws/zero/records/event", json={"fields": {"title": "Call Paul", "start": "2026-11-14T10:00"}}, headers=H)
        assert r.status_code == 200, r.text
        clock.tick(at("2026-11-14T10:00"))
        [a] = c.get("/api/alerts").json()
        assert c.post(f"/api/ws/zero/alerts/{a['id']}", json={"do": "maybe"}, headers=H).status_code == 400
        assert c.post(f"/api/ws/zero/alerts/{a['id']}", json={"do": "seen"}, headers=H).json() == {"ok": True}
        assert c.get("/api/alerts").json() == []


def test_agents_are_told_where_events_go(home):
    p = agent.system_prompt(store.workspace("zero"), 4747)
    assert "## Calendar" in p and "records/event" in p and "nowhere else" in p and "due" in p


def test_an_agents_event_with_no_alert_still_fires_at_its_start(home, monkeypatch):
    """An alert is the owner's notification: an agent's event (one date or a series) runs at its start without one."""
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append(tid))
    monkeypatch.setattr(store, "now", lambda: at("2026-11-14T09:00").isoformat(timespec="seconds"))
    t = store.create_thread("zero", "Triage")
    records.create("zero", "event", {"title": "Once", "start": "2026-11-14T10:00", "owner": "agent", "alert": None,
                                     "thread": t["id"]})
    records.create("zero", "event", {"title": "Daily", "start": "2026-11-14T18:00", "owner": "agent", "alert": None,
                                         "rrule": "FREQ=DAILY;COUNT=3", "thread": t["id"]})
    assert clock.tick(at("2026-11-14T09:59")) == 0
    assert clock.tick(at("2026-11-14T10:00")) == 1
    assert clock.tick(at("2026-11-14T18:00")) == 1
    assert clock.tick(at("2026-11-14T18:01")) == 0
    records.create("zero", "event", {"title": "Mine", "start": "2026-11-14T19:00", "alert": None})
    assert clock.tick(at("2026-11-14T19:05")) == 0  # the owner's own event with no alert stays quiet


def test_alerts_are_kept_until_the_pulse_names_a_workspace(home, monkeypatch):
    """Every page asks every 15 seconds: the ledgers and events are read again only once a workspace's file was written."""
    e = records.create("zero", "event", {"title": "Call Paul", "start": "2026-11-14T10:00", "alert": 15})
    clock.tick(at("2026-11-14T09:45"))
    assert [a["id"] for a in clock.alerts()] == [e["id"]]
    read = []
    ledger = clock._ledger
    monkeypatch.setattr(clock, "_ledger", lambda wid: read.append(wid) or ledger(wid))
    assert [a["id"] for a in clock.alerts()] == [e["id"]] and read == []  # nothing announced: kept
    clock.answer("zero", e["id"], "seen")  # the ledger written: the pulse names Zero
    assert clock.alerts() == [] and read


def test_a_series_that_cannot_fire_stops_no_other(home, monkeypatch):
    """A specialist removed by hand leaves its series behind: it fails alone, and the workspace's other events still run."""
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: None)
    monkeypatch.setattr(store, "now", lambda: at("2026-11-14T09:00").isoformat(timespec="seconds"))
    records.create("zero", "event", {"title": "Broken", "start": "2026-11-14T10:00", "owner": "agent", "rrule": "FREQ=DAILY;COUNT=3"})
    records.create("zero", "event", {"title": "Fine", "start": "2026-11-14T10:00", "owner": "agent", "rrule": "FREQ=DAILY;COUNT=3"})
    real = clock.series.occur
    def occur(wid, sid, occ, by=""):
        if records.get(wid, "event", sid)["fields"]["title"] == "Broken":
            raise records.Refused("agent: there is no agent 'gone' here")
        return real(wid, sid, occ, by=by)
    monkeypatch.setattr(clock.series, "occur", occur)
    assert clock.tick(at("2026-11-14T10:00")) == 1
    assert clock.tick(at("2026-11-14T10:01")) == 0  # the broken one is not tried again for the same date


def test_a_series_runs_each_date_apart_and_reports_to_its_thread(home, monkeypatch):
    """Each date of an agent's series runs in a light thread of its own; its reply comes back to the series' thread as a
    report, which the next run is given and that thread's agent is told at its next turn."""
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append(tid))
    monkeypatch.setattr(store, "now", lambda: at("2026-11-14T09:00").isoformat(timespec="seconds"))
    t = store.create_thread("zero", "Marketplace watch", model="claude-fable-5-2")
    s = records.create("zero", "event", {"title": "Watch", "start": "2026-11-14T10:00", "owner": "agent", "alert": None,
                                         "rrule": "FREQ=DAILY;COUNT=3", "note": "Look for a plotter.", "thread": t["id"]})
    assert clock.tick(at("2026-11-14T10:00")) == 1
    [run] = started
    r = store.get_thread("zero", run)
    assert run != t["id"] and r["reports"] == {"thread": t["id"], "series": s["id"]} and r["background"]
    assert r["model"] == "claude-fable-5-2" and not r.get("parent")  # its branch merges into the folder, not into the series' thread
    assert "Look for a plotter." in r["messages"][0]["text"] and "no report of this series yet" in r["messages"][0]["text"]
    assert len(store.get_thread("zero", t["id"])["messages"]) == 1  # nothing added to the long thread, no turn there

    reply = store.add_message("zero", run, "Main", "agent", "Nothing new: the HP at 100 $ is still listed.")["messages"][-1]
    agent._report("zero", store.get_thread("zero", run), reply)
    home_ = store.get_thread("zero", t["id"])
    m = home_["messages"][-1]
    assert m["role"] == "agent" and m["report"]["run"] == run and "HP at 100" in m["text"] and f"/{run})" in m["text"]
    assert store.get_thread("zero", run)["suggest_archive"]

    assert clock.tick(at("2026-11-15T10:00")) == 1  # the next date is given the last report
    assert "HP at 100" in store.get_thread("zero", started[-1])["messages"][0]["text"]

    told = agent._reported(home_)
    assert "HP at 100" in told and agent._reported(home_) == ""  # told once


def test_apart_false_keeps_a_series_in_its_thread_and_a_series_with_no_thread_gets_one(home, monkeypatch):
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append(tid))
    monkeypatch.setattr(store, "now", lambda: at("2026-11-14T09:00").isoformat(timespec="seconds"))
    t = store.create_thread("zero", "Contacts")
    records.create("zero", "event", {"title": "Pass", "start": "2026-11-14T10:00", "owner": "agent", "alert": None,
                                     "rrule": "FREQ=DAILY;COUNT=3", "apart": False, "thread": t["id"]})
    clock.tick(at("2026-11-14T10:00"))
    assert started == [t["id"]] and store.get_thread("zero", t["id"])["messages"][-1]["pending"]
    s = records.create("zero", "event", {"title": "Hourly check", "start": "2026-11-14T11:00", "owner": "agent", "alert": None,
                                         "rrule": "FREQ=DAILY;COUNT=3"})
    clock.tick(at("2026-11-14T11:00"))
    home_ = records.get("zero", "event", s["id"])["fields"]["thread"]
    assert home_ and store.get_thread("zero", started[-1])["reports"]["thread"] == home_ != started[-1]
