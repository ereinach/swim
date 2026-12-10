import shutil
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from swim import agent, auth, clock, records, rrule, series, store

H = {"X-Swim": "1"}
REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: None)
    store.init()
    return tmp_path


def at(s: str) -> datetime:
    return records.when(s)


def dates(rule: str, start: str, n: int = 5, **kw) -> list[str]:
    return [rrule.write(d, start) for d in rrule.dates(rrule.parse(rule), start, limit=n, **kw)]


def test_the_rules_read():
    assert dates("FREQ=WEEKLY;BYDAY=SU", "2026-11-15T10:00", 3) == ["2026-11-15T10:00", "2026-11-22T10:00", "2026-11-29T10:00"]
    assert dates("FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR", "2026-11-13T08:00", 3) == ["2026-11-13T08:00", "2026-11-16T08:00", "2026-11-17T08:00"]
    assert dates("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,TH", "2026-11-12", 4) == ["2026-11-12", "2026-11-23", "2026-11-26", "2026-12-07"]
    assert dates("FREQ=MONTHLY;BYDAY=1MO", "2026-11-02", 3) == ["2026-11-02", "2026-12-07", "2027-01-04"]
    assert dates("FREQ=MONTHLY;BYDAY=-1FR", "2026-11-27", 2) == ["2026-11-27", "2026-12-25"]
    assert dates("FREQ=MONTHLY;BYMONTHDAY=-1", "2027-01-31", 3) == ["2027-01-31", "2027-02-28", "2027-03-31"]
    assert dates("FREQ=MONTHLY", "2027-01-31", 3) == ["2027-01-31", "2027-03-31", "2027-05-31"]  # as the RFC: no 31st, no date
    assert dates("FREQ=MINUTELY;INTERVAL=10;COUNT=3", "2026-11-13T10:00", 9) == ["2026-11-13T10:00", "2026-11-13T10:10", "2026-11-13T10:20"]
    assert dates("FREQ=DAILY;UNTIL=20261115", "2026-11-13T10:00", 9) == ["2026-11-13T10:00", "2026-11-14T10:00", "2026-11-15T10:00"]
    assert dates("RRULE:FREQ=YEARLY", "2028-02-29", 2) == ["2028-02-29", "2032-02-29"]
    # a series running for years is not walked from its start
    assert dates("FREQ=MINUTELY;INTERVAL=5", "2020-01-01T00:00", 1, after=datetime(2026, 11, 13, 10, 2)) == ["2026-11-13T10:05"]
    for bad, why in [("FREQ=SECONDLY", "FREQ"), ("FREQ=DAILY;BYHOUR=24", "not an hour"), ("FREQ=DAILY;BYSETPOS=1", "BYSETPOS is not read"), ("FREQ=MINUTELY", "5 minutes"),
                     ("FREQ=WEEKLY;BYDAY=1MO", "for a month"), ("FREQ=DAILY;COUNT=2;UNTIL=20270101", "one or the other")]:
        with pytest.raises(ValueError, match=why):
            rrule.parse(bad)
    assert rrule.says(rrule.parse("FREQ=MONTHLY;BYDAY=1MO;COUNT=4"), "2026-11-02T09:00") == "every month on the first Monday at 09:00, 4 times"


def test_byhour():
    assert dates("FREQ=HOURLY;BYHOUR=8,9", "2027-01-01T07:00", 3) == ["2027-01-01T08:00", "2027-01-01T09:00", "2027-01-02T08:00"]
    assert dates("FREQ=DAILY;BYHOUR=17,9", "2027-01-01T07:30", 4) == ["2027-01-01T09:30", "2027-01-01T17:30", "2027-01-02T09:30", "2027-01-02T17:30"]
    assert dates("FREQ=WEEKLY;BYDAY=MO;BYHOUR=9,17", "2027-01-04T10:00", 3) == ["2027-01-04T17:00", "2027-01-11T09:00", "2027-01-11T17:00"]
    # COUNT counts the kept dates; a long series is not walked from its start
    assert dates("FREQ=HOURLY;BYHOUR=22,8;COUNT=3", "2027-01-01T21:00", 9) == ["2027-01-01T22:00", "2027-01-02T08:00", "2027-01-02T22:00"]
    assert dates("FREQ=HOURLY;BYHOUR=8", "2020-01-01T08:15", 1, after=datetime(2026, 11, 13, 10)) == ["2026-11-14T08:15"]
    hours = ",".join(map(str, range(8, 23)))
    rule = rrule.parse(f"freq=hourly;byhour={hours}")
    assert rrule.text(rule) == f"FREQ=HOURLY;BYHOUR={hours}"
    assert rrule.says(rrule.parse("FREQ=HOURLY;BYHOUR=8,9"), "2027-01-01T07:00") == "every hour in the hours 8, 9"
    assert rrule.says(rrule.parse("FREQ=DAILY;BYHOUR=9,17"), "2027-01-01T07:30") == "every day at 09:30, 17:30"


def test_the_clock_fires_nothing_outside_byhour(home):
    s = records.create("zero", "event", {"title": "Fix", "start": "2027-01-01T08:00", "owner": "agent",
                                         "rrule": "FREQ=HOURLY;BYHOUR=" + ",".join(map(str, range(8, 23)))})
    assert clock.tick(at("2027-01-01T22:00")) == 1
    for night in ("2027-01-01T23:00", "2027-01-02T00:00", "2027-01-02T03:00", "2027-01-02T07:59"):
        assert clock.tick(at(night)) == 0
    assert clock.tick(at("2027-01-02T08:00")) == 1
    assert [r["fields"]["occurrence"] for r in records.find("zero", "event", series=s["id"])] == ["2027-01-01T22:00", "2027-01-02T08:00"]


def test_a_series_is_one_record_and_refuses_what_does_not_fit(home):
    s = records.create("zero", "event", {"title": "Review", "start": "2026-11-15T10:00", "rrule": "freq=weekly;byday=su"})
    assert s["fields"]["rrule"] == "FREQ=WEEKLY;BYDAY=SU"  # written back the standard way
    with pytest.raises(records.Refused, match="BYSETPOS"):
        records.create("zero", "event", {"title": "x", "start": "2026-11-15", "rrule": "FREQ=DAILY;BYSETPOS=1"})
    with pytest.raises(records.Refused, match="whole day"):
        records.create("zero", "event", {"title": "x", "start": "2026-11-15", "rrule": "FREQ=DAILY;BYHOUR=9"})
    with pytest.raises(records.Refused, match="ends"):  # an agent's series ends, or belongs to an agent
        records.create("zero", "event", {"title": "x", "start": "2026-11-15", "rrule": "FREQ=DAILY"}, by="Main")
    records.create("zero", "event", {"title": "x", "start": "2026-11-15", "rrule": "FREQ=DAILY;COUNT=3"}, by="Main")


def test_the_clock_fires_each_date_once_and_skips_what_it_missed(home, monkeypatch):
    # a series fires none of the dates before it was made: it is made the day before, whatever today is
    monkeypatch.setattr(store, "now", lambda: at("2026-11-15T12:00").isoformat(timespec="seconds"))
    s = records.create("zero", "event", {"title": "Standup", "start": "2026-11-16T09:00", "owner": "agent", "rrule": "FREQ=DAILY"})
    assert clock.tick(at("2026-11-16T08:59")) == 0
    assert clock.tick(at("2026-11-16T09:00")) == 1
    assert clock.tick(at("2026-11-16T09:01")) == 0
    [d] = records.find("zero", "event", series=s["id"])
    assert (d["fields"]["occurrence"], d["fields"]["rrule"]) == ("2026-11-16T09:00", None)
    assert clock.tick(at("2026-11-20T09:30")) == 1  # four days off: the last one fires, once
    assert [r["fields"]["occurrence"] for r in records.find("zero", "event", series=s["id"])] == ["2026-11-16T09:00", "2026-11-20T09:00"]
    assert clock.tick(at("2026-12-20T09:30")) == 1  # a month off: one date fires, not thirty
    assert len(records.find("zero", "event", series=s["id"])) == 3
    assert clock.tick(at("2026-12-21T09:00")) == 1


def test_this_following_and_all(home, monkeypatch):
    # "all" carries a change to the dates still to come: it is made the day the series starts, whatever today is
    monkeypatch.setattr(series, "_now", lambda: at("2026-11-15T12:00"))
    s = records.create("zero", "event", {"title": "Sunday thoughts", "start": "2026-11-15T10:00", "rrule": "FREQ=WEEKLY;BYDAY=SU"})
    sid = s["id"]
    with pytest.raises(records.Refused, match="scope"):
        series.edit("zero", sid, {"title": "x"})
    # this: one date moves; the series is untouched
    moved = series.edit("zero", sid, {"start": "2026-11-23T10:00"}, "this", "2026-11-22T10:00")
    assert moved["fields"]["series"] == sid and records.get("zero", "event", sid)["fields"]["start"] == "2026-11-15T10:00"
    assert series.next_dates("zero", records.get("zero", "event", sid), at("2026-11-16T00:00"), 2) == ["2026-11-29T10:00", "2026-12-06T10:00"]
    with pytest.raises(records.Refused, match="not a date"):
        series.edit("zero", sid, {"title": "x"}, "this", "2026-11-24T10:00")
    # this, on a date taken off
    series.remove("zero", sid, "this", "2026-11-29T10:00")
    assert clock.tick(at("2026-11-29T10:00")) == 0
    # following: split at 6 December, on Mondays from there
    new = series.edit("zero", sid, {"rrule": "FREQ=WEEKLY;BYDAY=MO", "start": "2026-12-07T10:00"}, "following", "2026-12-06T10:00")
    old = records.get("zero", "event", sid)["fields"]
    assert old["rrule"] == "FREQ=WEEKLY;BYDAY=SU;UNTIL=20261206T095959"
    assert new["fields"]["rrule"] == "FREQ=WEEKLY;BYDAY=MO" and new["fields"]["start"] == "2026-12-07T10:00"
    assert series.next_dates("zero", records.get("zero", "event", sid), at("2026-11-30T00:00")) == []
    # all: a title change reaches the dates to come that were edited; the moved date keeps its time
    series.edit("zero", sid, {"title": "Thoughts"}, "all")
    assert records.get("zero", "event", moved["id"])["fields"] == {**moved["fields"], "title": "Thoughts"}
    # once the date it stood for has passed, a date moved later is still to come, and still follows
    monkeypatch.setattr(series, "_now", lambda: at("2026-11-22T12:00"))
    moved = records.get("zero", "event", moved["id"])
    series.edit("zero", sid, {"title": "Sunday thoughts"}, "all")
    assert records.get("zero", "event", moved["id"])["fields"] == {**moved["fields"], "title": "Sunday thoughts"}
    series.edit("zero", sid, {"title": "Thoughts"}, "all")
    assert records.get("zero", "event", moved["id"])["fields"] == {**moved["fields"], "title": "Thoughts"}
    # following on a series with COUNT splits the count
    c = records.create("zero", "event", {"title": "Check", "start": "2026-11-13T10:00", "rrule": "FREQ=DAILY;COUNT=5"})
    rest = series.edit("zero", c["id"], {"title": "Check later"}, "following", "2026-11-15T10:00")
    assert records.get("zero", "event", c["id"])["fields"]["rrule"] == "FREQ=DAILY;COUNT=2"
    assert rest["fields"]["rrule"] == "FREQ=DAILY;COUNT=3"
    # remove all takes the dates of its own too
    series.remove("zero", sid, "all")
    assert records.find("zero", "event", series=sid) == []


def test_the_api_asks_which_dates(home):
    from swim import server
    with TestClient(server.app) as client:
        s = client.post("/api/ws/zero/records/event", json={"fields": {"title": "Review", "start": "2026-11-15", "rrule": "FREQ=WEEKLY"}}, headers=H).json()
        r = client.patch(f"/api/ws/zero/records/event/{s['id']}", json={"fields": {"title": "x"}}, headers=H)
        assert r.status_code == 400 and "scope" in r.json()["detail"]
        r = client.patch(f"/api/ws/zero/records/event/{s['id']}", json={"fields": {"title": "Late review"}, "scope": "this", "occurrence": "2026-11-22"}, headers=H)
        assert r.json()["fields"]["occurrence"] == "2026-11-22"
        assert client.delete(f"/api/ws/zero/records/event/{s['id']}?scope=following&occurrence=2026-11-29", headers=H).json() == {"ok": True}
        assert records.get("zero", "event", s["id"])["fields"]["rrule"] == "FREQ=WEEKLY;UNTIL=20261128T235959"
