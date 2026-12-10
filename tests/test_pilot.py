import threading
import time

import pytest

from swim import permissions, pilot, store

from test_records import home  # noqa: F401  (the fixture)


@pytest.fixture
def desk(monkeypatch):
    """A desktop app that answers each command with what `page` says of it, and keeps what it was asked."""
    asked, stop = [], threading.Event()
    desk = {"asked": asked, "page": lambda cmd: {"url": "https://portal.example", "parts": []}}
    monkeypatch.setattr(pilot, "_seen", time.time())

    def loop():
        while not stop.is_set():
            cmd = pilot.next(0.2)
            if cmd:
                asked.append(cmd)
                pilot.done(cmd["id"], desk["page"](cmd))

    app = threading.Thread(target=loop, daemon=True)
    app.start()
    yield desk
    stop.set()
    app.join()  # or it would take the next test's first command


def test_a_command_goes_to_the_desktop_app_and_its_answer_comes_back(home, desk):
    assert pilot.act("zero", {"do": "read"}) == {"url": "https://portal.example", "parts": []}
    assert desk["asked"][0]["wid"] == "zero" and desk["asked"][0]["do"] == "read"
    with pytest.raises(ValueError, match="do: one of"):
        pilot.act("zero", {"do": "wipe"})


def test_without_the_desktop_app_it_says_so(home, monkeypatch):
    monkeypatch.setattr(pilot, "_seen", 0.0)
    monkeypatch.setattr(pilot.headless, "ready", lambda: False)  # and this Swim has no browser of its own
    with pytest.raises(pilot.Away, match="desktop app is not open"):
        pilot.act("zero", {"do": "read"})


def test_an_agent_cannot_say_it_is_sure(home, desk):
    desk["page"] = lambda cmd: {"final": 'Click "Submit"', "url": "https://portal.example"} if not cmd.get("sure") else {"url": "done"}
    t = store.create_thread("zero", "File the return")

    def owner(choice):
        end = time.time() + 5
        while not permissions.pending(store.get_thread("zero", t["id"])):
            if time.time() > end:
                return
            time.sleep(0.05)
        a = permissions.pending(store.get_thread("zero", t["id"]))[0]
        assert a["tool"] == "Browser" and 'Click "Submit"' in a["what"] and "portal.example" in a["what"] and a["risk"]
        permissions.answer("zero", t["id"], a["id"], choice)

    threading.Thread(target=owner, args=("deny",), daemon=True).start()
    got = pilot.act("zero", {"do": "click", "ref": 3, "sure": True}, t["id"])
    assert got["refused"] and [c.get("sure") for c in desk["asked"]] == [None]  # asked once, not sure, and not done

    threading.Thread(target=owner, args=("once",), daemon=True).start()
    assert pilot.act("zero", {"do": "click", "ref": 3}, t["id"]) == {"url": "done"}
    assert desk["asked"][-1]["sure"] is True


def test_an_allowed_tool_still_asks_for_a_final_step(home, desk):
    """Even with Browser on "allow" in the preferences: a risk is always put to the owner."""
    permissions.set_global("Browser", "allow")
    t = store.create_thread("zero", "File the return")
    got = permissions.request("zero", t["id"], "Browser", {"command": "Click"}, pilot.RISK)
    assert got["decision"] == "wait"


def test_an_agent_reads_the_console_and_every_workspace_is_told_how(home, desk):
    desk["page"] = lambda cmd: {"url": "http://localhost:5173", "logs": [{"level": "error", "message": "boom"}]}
    assert pilot.act("zero", {"do": "console", "serious": True})["logs"][0]["message"] == "boom"
    assert desk["asked"][0]["serious"] is True
    for told in (pilot.prompt("zero"), pilot.dev_prompt("zero")):
        assert '{"do": "console"}' in told and "`errors`" in told


def test_the_phones_hands_are_the_owners_and_what_is_done_is_kept(home, desk):
    from fastapi import HTTPException
    from swim.routes import pilot as route

    class Req:
        headers = {"x-swim-agent": "x"}
        state = type("S", (), {"agent": "x"})()

    with pytest.raises(HTTPException):
        route.browser_act("phone", {"do": "tap", "x": 0.5, "y": 0.5}, Req())
    pilot.act("phone", {"do": "tap", "x": 0.5, "y": 0.5})
    pilot.act("phone", {"do": "click", "ref": 3}, "t1")
    pilot.act("phone", {"do": "view"})
    log = pilot.activity("phone")
    assert [(l["who"], l["do"]) for l in log] == [("you", "tap"), ("agent", "click")]
