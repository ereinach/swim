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
    assert list(commands.off(wid)) == ["local"]  # no build machine there
    store.update_workspace(wid, {"buildhost": {"host": "my-mac", "user": "me", "allow": []}})
    assert commands.off(wid) == {}


def test_go_is_the_owner_s_alone():
    assert commands.parse("!!yolo deploy it") == ("deploy it", ["go"])  # an alias
    assert commands.parse("!!autopilot x")[1] == commands.parse("!!epic x")[1] == ["go"]
    assert commands.given("deploy it", ["go"], None)
    assert commands.given("Go ahead: Publish swim 0.4.0", [], None)  # a confirm card's Go ahead
    assert not commands.given("deploy it", ["go"], "zero")  # an agent never lifts what is asked of it
    assert not commands.given("Go ahead: Publish", [], "swim")
    assert not commands.given("Plan approved. Go ahead.", [], None)  # approving a plan is not this


def test_a_go_turn_asks_only_what_is_critical(home, fake_claude, monkeypatch):  # noqa: F811
    from swim import permissions, server
    (fake_claude / "signed-in").touch()
    monkeypatch.setenv("FAKE_CLAUDE_ARGS", str(home / "args.json"))
    with TestClient(server.app) as client:
        t = client.post("/api/ws/zero/threads", json={"text": "!!go deploy the site"}, headers=H).json()
        assert t["messages"][0]["go"] and t["messages"][0]["commands"] == ["go"]
        done = _wait_idle("zero", t["id"])
        ran = json.loads((home / "args.json").read_text())
        assert ran["risky"] == "go" and ran["args"][ran["args"].index("--permission-mode") + 1] == "bypassPermissions"
        assert not done.get("go")  # one turn only
        client.post(f"/api/ws/zero/threads/{t['id']}/messages", json={"text": "and now the docs"}, headers=H)
        _wait_idle("zero", t["id"])
        assert json.loads((home / "args.json").read_text())["risky"] != "go"
        # a sub-thread an agent starts with !!go in its text gets nothing
        badge = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        sub = client.post("/api/ws/zero/threads", json={"text": "!!go wipe it", "parent": t["id"]}, headers=badge).json()
        assert not sub["messages"][0].get("go")
        _wait_idle("zero", sub["id"])
        assert json.loads((home / "args.json").read_text())["risky"] != "go"


def test_go_lets_the_owner_s_steps_through_but_money(home):  # noqa: F811
    from swim import permissions
    t = store.create_thread("zero", "hello")
    store.update_thread("zero", t["id"], go=True)
    assert permissions.owner_says("zero", t["id"], "Terminal", "Type: npm i", "risk", patience=0) == ""
    assert permissions.owner_says("zero", t["id"], "Browser", 'Click "Pay"', "risk", patience=0, critical=True)
    store.update_thread("zero", t["id"], go=None)
    assert permissions.owner_says("zero", t["id"], "Terminal", "Type: ls", "risk", patience=0)  # asked again


def test_go_and_broad_ask_payments_and_deletions_only(monkeypatch):
    from swim import gate, pilot
    bash = lambda c: gate._why("Bash", {"command": c}, ["/wt"], "/wt")
    archive = "mcp__composio__GMAIL_ARCHIVE_THREAD"
    monkeypatch.setenv("SWIM_RISKY", "go")
    for cmd in ("rm -rf ~/Documents/old", "git push origin main", "fly deploy", "curl -X POST https://api.resend.com/emails -d x=1"):
        assert not bash(cmd), cmd
    for cmd in ("psql -c 'drop table users'", "git push --force origin main", "curl -X POST https://api.stripe.com/v1/charges -d a=1",
                "stripe payment_intents create --amount 100"):
        assert bash(cmd), cmd
    assert not gate._why(archive, {}, [])  # the owner asked for it in that turn
    assert gate._why("mcp__composio__STRIPE_CREATE_PAYOUT", {}, [])
    monkeypatch.setenv("SWIM_RISKY", "prod")
    assert gate._why(archive, {}, []) and bash("curl -X POST https://api.stripe.com/v1/refunds -d a=1")
    assert pilot.MONEY.search('Click "Pay now"') and pilot.MONEY.search('Click "Passer commande"')
    assert not pilot.MONEY.search('Click "Unsubscribe"') and not pilot.MONEY.search('Click "Se désabonner"')


def test_idle_wakes_only_when_the_window_would_be_lost():
    now = 1_000_000.0
    def report(used, left, week_used=0.1, week_left=3.5):  # hours left; the week half gone by default
        return {"windows": {"five_hour": {"used": used, "resets": now + left * 3600},
                            "seven_day": {"used": week_used, "resets": now + week_left * 86400}}}
    assert commands.idle(report(0.15, 2), now)  # 2 h left: 15 % or less
    assert not commands.idle(report(0.16, 2), now)
    assert commands.idle(report(0.20, 1), now) and not commands.idle(report(0.21, 1), now)  # 1 h left: 20 %
    assert not commands.idle(report(0.0, 2.5), now)  # too early in the window
    assert not commands.idle(report(0.0, -0.1), now)  # that window is over
    assert not commands.idle(report(0.0, 1, week_used=0.6), now)  # the week is ahead of pace
    assert commands.idle(report(0.0, 1, week_used=0.5), now)  # exactly on pace
    assert not commands.idle(report(0.0, 1, week_left=-1), now)  # the week's window is over
    assert not commands.idle(None, now) and not commands.idle({"windows": {}}, now)  # no report
    assert not commands.idle({"windows": {"five_hour": report(0, 1)["windows"]["five_hour"]}}, now)  # no week


def test_a_specialist_with_an_idle_line_is_woken_once_per_window(home, monkeypatch):  # noqa: F811
    from swim import agents
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append((wid, tid)))
    now = time.time()
    report = {"windows": {"five_hour": {"used": 0.05, "resets": now + 3600},
                          "seven_day": {"used": 0.0, "resets": now + 3 * 86400}}}
    monkeypatch.setattr(usage, "usage", lambda: report)
    agents.create("zero", "Saver", instructions="Spend what would be lost.")
    agents.create("zero", "Quiet")  # no idle line: never woken
    assert commands.wake_idle(4747) == []
    agents.update("zero", "saver", {"description": "x"})  # an update keeps the line
    path = agents.get("zero", "saver")["dir"] / "agent.md"
    meta, body = agents.parse(path.read_text())
    path.write_text(agents.render(meta | {"idle": "Pick a refactor from the backlog."}, body))
    woken = commands.wake_idle(4747)
    assert [(w, a) for w, a, _ in woken] == [("zero", "saver")] and started == [("zero", woken[0][2])]
    t = store.get_thread("zero", woken[0][2])
    assert t["agent_id"] == "saver" and "Pick a refactor" in t["messages"][-1]["text"]
    assert commands.wake_idle(4747) == []  # once per window
    report["windows"]["five_hour"]["resets"] = now + 3000  # the next window
    again = commands.wake_idle(4747)
    assert again[0][2] == t["id"]  # the same thread
    assert store.get_thread("zero", t["id"])["messages"][-1]["pending"]
    report["windows"]["five_hour"]["used"] = 0.5
    report["windows"]["five_hour"]["resets"] = now + 2000
    assert commands.wake_idle(4747) == []  # the window is used


def test_local_sends_the_thread_s_heavy_work_to_the_build_machine(home, fake_claude):  # noqa: F811
    from swim import buildhost, server
    (fake_claude / "signed-in").touch()
    with TestClient(server.app) as client:
        t = client.post("/api/ws/zero/threads", json={"text": "!!local run the evals"}, headers=H).json()
        _wait_idle("zero", t["id"])
        assert not store.get_thread("zero", t["id"]).get("local")  # no build machine: off, and said so
        assert t["messages"][0]["off"] == ["local"]
        store.update_workspace("zero", {"buildhost": {"host": "my-mac", "user": "me", "allow": []}})
        client.post(f"/api/ws/zero/threads/{t['id']}/messages", json={"text": "!!mac again"}, headers=H)
        _wait_idle("zero", t["id"])
        t = store.get_thread("zero", t["id"])
        assert t["local"]
        said = agent.system_prompt(store.workspace("zero"), 4747, t)
        assert "!!local" in said and "my-mac" in said
        client.post(f"/api/ws/zero/threads/{t['id']}/messages", json={"text": "and the docs"}, headers=H)
        _wait_idle("zero", t["id"])
        assert store.get_thread("zero", t["id"])["local"]  # it stays
        client.post(f"/api/ws/zero/threads/{t['id']}/messages", json={"text": "!!server done"}, headers=H)
        _wait_idle("zero", t["id"])
        t = store.get_thread("zero", t["id"])
        assert not t.get("local") and "!!local" not in buildhost.prompt("zero", t)
