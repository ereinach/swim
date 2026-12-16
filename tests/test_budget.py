"""The specialists' budget: their spend per agent, and the reserve of the subscription kept for the owner (budget.py)."""
import time
from datetime import date, timedelta

from fastapi.testclient import TestClient

from swim import agent, agents, budget, settings, store, usage
from test_swim import H, _wait_idle, fake_claude, home  # noqa: F401  (fixtures)


def report(five, week=0.1, now=None):
    now = now or time.time()
    return {"windows": {"five_hour": {"used": five, "resets": now + 3600}, "seven_day": {"used": week, "resets": now + 86400}}}


def test_short_names_the_window_under_the_reserve():
    now = 1_000_000.0
    assert budget.short(report(0.5, now=now), now, keep=30) == ""
    assert budget.short(report(0.8, now=now), now, keep=30) == "five_hour"
    assert budget.short(report(0.1, 0.95, now=now), now, keep=30) == "seven_day"
    over = {"windows": {"five_hour": {"used": 0.99, "resets": now - 1}}}
    assert budget.short(over, now, keep=30) == ""  # that window reset: it starts unused
    assert budget.short(None, now) == "" and budget.short(report(0.99, now=now), now, keep=0) == ""


def test_the_reserve_is_a_preference(home):  # noqa: F811
    assert budget.reserve() == 30
    settings.set_preferences(agent_reserve=50)
    assert budget.reserve() == 50
    try:
        settings.set_preferences(agent_reserve=95)
        raise AssertionError("a reserve of 95 % is refused")
    except ValueError:
        pass


def test_spend_is_kept_per_agent_and_week(home):  # noqa: F811
    today = date.today()
    budget.spent("zero", "sdr", 1.25)
    budget.spent("zero", "sdr", 0.75)
    budget.spent("zero", "sdr", 4.0, today - timedelta(days=9))
    budget.spent("zero", "", 3.0)  # Main, apart
    budget.spent("zero", "sdr", None)  # nothing reported: nothing written
    assert budget.week("sdr") == {"usd": 2.0, "runs": 2, "before": 4.0}
    assert budget.week("main:zero")["usd"] == 3.0


def test_a_specialists_own_turn_waits_for_the_reserve(home, fake_claude, monkeypatch):  # noqa: F811
    from swim.server import app
    (fake_claude / "signed-in").touch()
    agents.seed_agents()
    busy = report(0.85)
    monkeypatch.setattr(usage, "usage", lambda: busy)
    with TestClient(app) as client:
        t = store.create_thread("zero", "Calendar: **Weekly check**", who="Calendar", agent_id="warden")
        held = agent.start("zero", t["id"], 4747)
        assert held["reserve"]["window"] == "five-hour" and not agent.running(held)
        page = client.get("/api/ws/zero/agents/warden").json()["budget"]
        assert page["held"][0]["thread"] == t["id"] and page["short"] == "five-hour"
        assert "Left now: 15 % of the five-hour window" in agents.prompt("zero", "warden")
        assert budget.wake(4747) == []  # still no room
        # the owner's message always runs
        mine = client.post("/api/ws/zero/threads", json={"text": "check the keys now", "agent": "warden"}, headers=H).json()
        assert not mine.get("reserve")
        _wait_idle("zero", mine["id"])
        assert budget.week("warden")["runs"] == 1
        busy["windows"]["five_hour"]["used"] = 0.2
        assert budget.wake(4747) == [("zero", t["id"])]
        done = _wait_idle("zero", t["id"])
        assert not done.get("reserve") and done["messages"][-1]["role"] == "agent"
        assert budget.week("warden")["runs"] == 2
        # Main's turns never wait
        busy["windows"]["five_hour"]["used"] = 0.95
        m = store.create_thread("zero", "Calendar: tidy", who="Calendar")
        assert not agent.start("zero", m["id"], 4747).get("reserve")
        _wait_idle("zero", m["id"])


def test_cards_waiting_are_counted(home):  # noqa: F811
    t = store.create_thread("zero", "write to Paul", agent_id="sdr")
    store.add_message("zero", t["id"], "SDR", "agent", "Here.", extra={"emails": [{"to": "p@x.co"}, {"to": "q@x.co", "sent": "now"}]})
    assert budget.cards("sdr") == [{"workspace": "zero", "thread": t["id"], "title": t["title"], "count": 1}]
    assert "1 of your emails and messages wait" in budget.prompt("zero", "sdr")
