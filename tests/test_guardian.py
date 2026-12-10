import shutil
from datetime import datetime, timedelta

import pytest

from swim import auth, dashboard, guardian, store

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    store.init()
    return tmp_path


# a Wednesday, mid-afternoon
NOW = datetime(2026, 11, 11, 15, 0).astimezone()


def on(wid="zero", **g):
    store.update_workspace(wid, {"guardian": guardian.clean({"on": True, "why": "I lose my evenings to this", **g})})


def screen(minutes, wid="zero"):
    start = NOW.replace(hour=9, minute=0)
    for i in range(minutes):
        dashboard.seen(wid, start + timedelta(minutes=i))


def test_settings_are_checked():
    with pytest.raises(ValueError, match="why"):
        guardian.clean({"on": True})
    with pytest.raises(ValueError, match="HH:MM"):
        guardian.clean({"start": "25:00", "end": "18:00"})
    with pytest.raises(ValueError, match="both"):
        guardian.clean({"start": "09:00"})
    g = guardian.clean({"on": True, "why": " rest ", "hours": "2.5", "days": [4, 0, 0], "start": "9:00", "end": "18:00"})
    assert g == {"on": True, "why": "rest", "hours": 2.5, "days": [0, 4], "start": "09:00", "end": "18:00"}


def test_off_or_within_limits_it_says_nothing(home):
    screen(200)
    assert guardian.check("zero", NOW) is None  # off
    on(hours=4, days=[0, 1, 2, 3, 4], start="09:00", end="18:00")
    assert guardian.check("zero", NOW) is None


def test_it_steps_in_past_the_daily_limit_with_why_and_what_was_done(home):
    on(hours=3)
    screen(190)
    g = guardian.check("zero", NOW)
    assert g["reasons"] == ["You have been on Zero for 3 h 10 today. You gave it 3 h 00."]
    assert g["why"] == "I lose my evenings to this" and g["today"]["minutes"] == 190 and g["promise"] is None


def test_it_steps_in_outside_the_days_and_hours_kept(home):
    on(days=[0, 1, 2, 3, 4], start="09:00", end="12:00")
    assert guardian.check("zero", NOW)["reasons"] == ["It is Wed 15:00. You keep Zero to Mon–Fri, 09:00–12:00."]
    on(days=[0, 1, 2, 3, 4], start="22:00", end="02:00")  # past midnight
    g = guardian.settings("zero")
    assert not guardian.outside(g, NOW.replace(hour=1)) and not guardian.outside(g, NOW.replace(hour=23))
    assert guardian.outside(g, NOW.replace(hour=3))
    on(days=[5, 6])
    assert "Sat, Sun" in guardian.check("zero", NOW)["reasons"][0]


def test_a_snooze_needs_what_must_be_done_and_comes_back_with_it(home):
    on(hours=1)
    screen(70)
    with pytest.raises(ValueError, match="what has to be done"):
        guardian.snooze("zero", 15, "  ", NOW)
    guardian.snooze("zero", 15, "Merge the login thread", NOW)
    assert guardian.check("zero", NOW + timedelta(minutes=10)) is None
    g = guardian.check("zero", NOW + timedelta(minutes=20))
    assert g["promise"] == {"text": "20 min ago, you said you would leave once this was done:", "leave_when": "Merge the login thread"}
    assert g["snoozes"] == 1 and g["nudge"] == guardian.NUDGES[1]
    assert "Merge the login thread" in guardian.for_agent("zero", NOW + timedelta(minutes=20))


def test_stopping_gives_a_few_minutes_then_reminds(home):
    on(hours=1)
    screen(70)
    guardian.stop("zero", NOW)
    assert guardian.check("zero", NOW + timedelta(minutes=5)) is None
    g = guardian.check("zero", NOW + timedelta(minutes=12))
    assert g["promise"]["text"] == "12 min ago, you said you were stopping."
    assert guardian.for_agent("zero", NOW) == ""  # nothing promised to steer toward


def test_only_the_owner_answers_the_guardian(home):
    from fastapi.testclient import TestClient

    from swim import permissions, server
    on(hours=1)
    c = TestClient(server.app)
    agent = {"X-Swim": "1", "X-Swim-Agent": permissions.badge("zero", "t1")}
    assert c.post("/api/ws/zero/guardian/stop", headers=agent).status_code == 403
    assert c.post("/api/ws/zero/guardian/snooze", headers=agent, json={"minutes": 15, "leave_when": "x"}).status_code == 403
    assert c.patch("/api/ws/zero", headers=agent, json={"guardian": {"on": False}}).status_code == 403
    assert c.post("/api/ws/zero/guardian/snooze", headers={"X-Swim": "1"}, json={"minutes": 15, "leave_when": "Ship it"}).status_code == 200
    assert c.get("/api/ws/zero/guardian", headers={"X-Swim": "1"}).json() == {"guardian": None}
