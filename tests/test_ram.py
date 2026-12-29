"""The queue: turns that wait for the machine's memory (ram.py)."""
from fastapi.testclient import TestClient

from swim import agent, ram, settings, store
from test_swim import H, _wait_idle, fake_claude, home  # noqa: F401  (fixtures)


def test_memory_is_read_where_the_system_says_it(tmp_path):
    p = tmp_path / "meminfo"
    p.write_text("MemTotal:        7511040 kB\nMemFree:          627000 kB\nMemAvailable:    2459648 kB\n")
    assert ram.read(str(p)) == 2402
    assert ram.read(str(tmp_path / "none")) is None  # a Mac, Windows: nothing known, nothing queued


def test_the_floor_is_a_preference(home):  # noqa: F811
    assert ram.floor() == 1000
    settings.set_preferences(agent_room=0)
    assert ram.floor() == 0


def test_a_turn_waits_only_when_memory_is_short_and_another_works(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ram, "_recent", [])
    monkeypatch.setattr(ram, "working", lambda: 1)
    monkeypatch.setattr(ram, "available", lambda: 600)
    assert ram.holds() == {"free": 600, "floor": 1000}
    monkeypatch.setattr(ram, "working", lambda: 0)
    assert ram.holds() is None  # never hold everything
    monkeypatch.setattr(ram, "working", lambda: 1)
    monkeypatch.setattr(ram, "available", lambda: 1800)
    assert ram.holds(now=100.0) is None
    ram.started(now=100.0)
    ram.started(now=100.0)
    assert ram.holds(now=110.0)  # two turns just started have not taken their memory yet
    assert ram.holds(now=100.0 + ram.SETTLE + 1) is None
    monkeypatch.setattr(ram, "available", lambda: None)
    assert ram.holds() is None
    monkeypatch.setattr(ram, "available", lambda: 10)
    settings.set_preferences(agent_room=0)
    assert ram.holds() is None  # switched off


def test_a_queued_turn_starts_when_there_is_room(home, fake_claude, monkeypatch):  # noqa: F811
    from swim.server import app
    (fake_claude / "signed-in").touch()
    monkeypatch.setattr(ram, "_recent", [])
    free = {"mb": 300}
    monkeypatch.setattr(ram, "available", lambda: free["mb"])
    monkeypatch.setattr(ram, "working", lambda: 1)  # another turn is at work
    with TestClient(app) as client:
        agents_turn = store.create_thread("zero", "Calendar: **Weekly check**", who="Calendar")
        mine = store.create_thread("zero", "Fix the footer")
        for t in (agents_turn, mine):
            held = agent.start("zero", t["id"], 4747)
            assert held["tight"]["free"] == 300 and not agent.running(held)
        assert [q["thread"] for q in ram.queue()] == [mine["id"], agents_turn["id"]]  # the owner's first
        row = next(r for r in client.get("/api/ws/zero/threads").json() if r["id"] == mine["id"])
        assert row["tight"] == "memory"
        assert ram.wake(4747) == []  # still short
        free["mb"] = 1400  # room for one: the one it starts counts for EACH until it settles
        assert ram.wake(4747) == [("zero", mine["id"])]
        _wait_idle("zero", mine["id"])
        assert "tight" not in store.get_thread("zero", mine["id"])
        assert store.get_thread("zero", agents_turn["id"])["tight"]
        client.post(f"/api/ws/zero/threads/{agents_turn['id']}/start", headers=H)  # Start now: past the queue
        _wait_idle("zero", agents_turn["id"])
        t = store.get_thread("zero", agents_turn["id"])
        assert "tight" not in t and t["messages"][-1]["role"] == "agent"


def test_a_turn_waits_while_the_processor_is_overloaded(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ram, "_recent", [])
    monkeypatch.setattr(ram, "working", lambda: 1)
    monkeypatch.setattr(ram, "cores", lambda: 8)
    monkeypatch.setattr(ram, "available", lambda: 4000)  # memory to spare
    monkeypatch.setattr(ram, "load", lambda: 13.0)
    assert ram.busy() == 150
    assert ram.holds() == {"load": 13.0, "most": 12.0, "cores": 8}
    monkeypatch.setattr(ram, "working", lambda: 0)
    assert ram.holds() is None  # never hold everything
    monkeypatch.setattr(ram, "working", lambda: 1)
    monkeypatch.setattr(ram, "load", lambda: 11.0)
    assert ram.holds(now=100.0) is None
    ram.started(now=100.0)
    ram.started(now=100.0)
    assert ram.holds(now=110.0)["load"] == 11.0  # two turns just started are not in the load yet
    assert ram.holds(now=100.0 + ram.SETTLE + 1) is None
    monkeypatch.setattr(ram, "load", lambda: 40.0)
    monkeypatch.setattr(ram, "available", lambda: None)  # a Mac: no memory read, the load still counts
    assert ram.holds()["most"] == 12.0
    settings.set_preferences(agent_load=0)
    assert ram.holds() is None  # switched off
    monkeypatch.setattr(ram, "load", lambda: None)
    settings.set_preferences(agent_load=150)
    assert ram.holds() is None  # Windows: nothing known
