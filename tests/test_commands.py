import json
import time

from fastapi.testclient import TestClient

from swim import agent, commands, store, usage
from test_swim import H, _wait_idle, fake_claude, home  # noqa: F401  (fixtures)


def test_parse_takes_known_commands_out_of_the_text():
    assert commands.parse("!!later fix the login !!FAST") == ("fix the login", ["later", "fast"])
    assert commands.parse("!!backlog the launch") == ("the launch", ["plan"])  # an alias
    assert commands.parse("wow!! and !!nope stay") == ("wow!! and !!nope stay", [])
    assert commands.parse("!!note") == ("", ["note"])


def test_asks_tell_the_agent_what_to_do(home):  # its own Zero, never the owner's
    said = agent._said("zero", {"text": "ship it", "commands": ["plan", "later"]})
    assert said.startswith("(From Swim, the owner's !!plan:") and said.endswith("ship it")
    assert "!!later" not in said  # later is Swim's, not the agent's


def test_later_starts_when_the_window_is_underpaced_by_half():
    now = 1_000_000.0
    report = lambda used, left: {"windows": {"five_hour": {"used": used, "resets": now + left * 3600}}}
    assert commands.due(report(0.10, 3), now)  # 40 % of the window gone, 10 % used
    assert not commands.due(report(0.80, 1), now)  # 80 % gone, 80 % used: wait for the next one
    assert not commands.due(report(0.25, 3), now)  # more than half the pace
    assert commands.due(report(0.90, -1), now)  # that window is over
    assert commands.due(None, now) and commands.due({"windows": {}}, now)  # nothing to wait for


def test_a_later_thread_waits_then_starts(home, fake_claude, monkeypatch):  # noqa: F811
    from swim.server import app
    (fake_claude / "signed-in").touch()
    monkeypatch.setenv("FAKE_CLAUDE_ARGS", str(home / "args.json"))
    busy = {"windows": {"five_hour": {"used": 0.9, "resets": time.time() + 3600}}}
    monkeypatch.setattr(usage, "usage", lambda: busy)
    with TestClient(app) as client:
        t = client.post("/api/ws/zero/threads", json={"text": "!!later tidy the docs"}, headers=H).json()
        assert t["later"] and not t["running"] and t["title"] == "tidy the docs"
        assert t["messages"][0]["commands"] == ["later"]
        assert next(x for x in client.get("/api/ws/zero/threads").json() if x["id"] == t["id"])["later"]
        assert agent.start("zero", t["id"], 4747)["later"]  # nothing else starts it either
        assert commands.wake(4747) == []  # the window has no room
        busy["windows"]["five_hour"]["used"] = 0.0
        assert commands.wake(4747) == [("zero", t["id"])]
        done = _wait_idle("zero", t["id"])
        assert not done["later"] and done["messages"][-1]["role"] == "agent"
        # !!fast runs the turn in fast mode, and Start now does not wait
        client.post(f"/api/ws/zero/threads/{t['id']}/messages", json={"text": "!!later !!fast again"}, headers=H)
        assert store.get_thread("zero", t["id"])["later"]
        client.post(f"/api/ws/zero/threads/{t['id']}/start", headers=H)
        _wait_idle("zero", t["id"])
        args = json.loads((home / "args.json").read_text())["args"]
        assert json.loads(args[args.index("--settings") + 1])["fastMode"] is True
        names = [c["name"] for c in client.get("/api/commands").json()]
        assert names[:2] == ["later", "fast"] and "plan" in names


def test_the_doctrine_is_now_the_principles():
    from swim import commands
    for word in ("principles", "doctrine"):  # the old word still works
        text, found = commands.parse(f"Always say why. !!{word}")
        assert found == ["principles"] and text == "Always say why."
    assert "principles" in commands.asks(["principles"])[0]


def test_a_command_off_in_its_workspace_is_kept_crossed_out_and_does_nothing(home):  # noqa: F811
    from swim import server
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    with TestClient(server.app) as c:
        listed = {x["name"]: x["off"] for x in c.get(f"/api/commands?ws={wid}").json()}
        assert listed["people"] and not listed["note"]  # People is off until ticked
        assert not {x["name"]: x["off"] for x in c.get("/api/commands?ws=zero").json()}["people"]
    t = store.create_thread(wid, "Met Marie")
    t["messages"][-1].update(commands=["people", "note"], off=["people"])
    said = agent._said(wid, t["messages"][-1])
    assert "address book" not in said and "knowledge base" in said
    store.update_workspace(wid, {"people": True})
    assert commands.off(wid) == {}
