import time

from fastapi.testclient import TestClient

from swim import records, replan, store

from test_history import H, _calls, claude, home  # noqa: F401  the fake Claude Code and its home


def _plan(wid, tid):
    records.set_plan(wid, tid, [{"title": "Build the panel", "status": "todo", "sub": False},
                                {"title": "Write the tests", "status": "run", "sub": False},
                                {"title": "Ship it", "status": "todo", "sub": False},
                                {"title": "Blocked one", "status": "block", "sub": False}], by="Main")


def _wait(wid, tid):
    end = time.time() + 60
    while (wid, tid) in replan._checking and time.time() < end:
        time.sleep(0.05)


def _status(wid, tid):
    return {k["title"]: k["status"] for k in records.plan(wid, tid)}


def test_steps_the_reply_shows_done_are_ticked_with_their_quote_and_can_be_put_back(home, claude, monkeypatch):
    monkeypatch.setattr(replan, "_checking", set())
    t = store.create_thread("zero", "build it")
    _plan("zero", t["id"])
    store.add_message("zero", t["id"], "Main", "agent", "I built the panel and merged it into main. Tests are next.")
    mid = store.get_thread("zero", t["id"])["messages"][-1]["id"]
    (claude / "answer").write_text("<done>\n['1 | built the panel', '2 | all tests written', '3 | made up words', '4 | merged it']\n</done>\n")
    assert replan.start("zero", t["id"], mid)
    _wait("zero", t["id"])
    # the quotes of 2 and 3 are not in the reply, 4 is blocked: only step 1 is ticked
    assert _status("zero", t["id"]) == {"Build the panel": "done", "Write the tests": "run", "Ship it": "todo", "Blocked one": "block"}
    [call] = _calls(claude)
    assert call["args"][call["args"].index("--model") + 1] == "haiku"
    [item] = store.get_thread("zero", t["id"])["messages"][-1]["replan"]
    assert item["quote"] == "built the panel" and item["was"] == "todo"

    from swim.server import app
    c = TestClient(app, headers=H)
    r = c.post(f"/api/ws/zero/threads/{t['id']}/replan/undo", json={"message": mid, "step": item["id"]})
    assert r.status_code == 200
    assert _status("zero", t["id"])["Build the panel"] == "todo"
    assert store.get_thread("zero", t["id"])["messages"][-1]["replan"][0]["undone"]
    assert c.post(f"/api/ws/zero/threads/{t['id']}/replan/undo", json={"message": mid, "step": item["id"]}).status_code == 404


def test_nothing_runs_when_no_step_is_open(home, claude, monkeypatch):
    monkeypatch.setattr(replan, "_checking", set())
    t = store.create_thread("zero", "x")
    assert not replan.start("zero", t["id"], 1)  # no plan
    records.set_plan("zero", t["id"], [{"title": "A", "status": "done", "sub": False}], by="Main")
    assert not replan.start("zero", t["id"], 1)
    assert not _calls(claude)


def test_a_thread_says_why_it_needs_the_owner():
    from swim import blocks
    assert blocks.why({"questions": [{}]}) == "reply"
    assert blocks.why({"confirm": {}}) == "waiting"
    assert blocks.why({"confirm": {}, "questions": [{}]}) == "reply"
    assert blocks.why({"checks": [{"ok": False}]}) == "error"
    assert blocks.why({"approve": {}}) == "waiting"
