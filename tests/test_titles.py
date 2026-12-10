import time

from fastapi.testclient import TestClient

from swim import store, titles

from test_history import H, _calls, claude, home  # noqa: F401  the fake Claude Code and its home


def _exchanges(wid, tid, n):
    for i in range(n):
        store.add_message(wid, tid, "You", "user", f"Question {i}")
        store.add_message(wid, tid, "Main", "agent", f"Answer {i}")


def _named(wid, tid, timeout=60):
    end = time.time() + timeout
    while (wid, tid) in titles._naming and time.time() < end:
        time.sleep(0.05)
    return store.get_thread(wid, tid)


def test_a_thread_is_named_after_its_1st_5th_and_15th_exchange_on_haiku(home, claude, monkeypatch):
    monkeypatch.setattr(titles, "_naming", set())
    (claude / "answer").write_text("<title>\nQuick question about titles.\n</title>\n")
    t = store.create_thread("zero", "hey, quick one")
    assert not titles.start("zero", t["id"])  # no reply yet
    _exchanges("zero", t["id"], 1)
    assert titles.start("zero", t["id"])  # the first reply
    assert _named("zero", t["id"])["title"] == "Quick question about titles"
    [call] = _calls(claude)
    assert "[Title so far]\nhey, quick one" in call["stdin"] and "Answer 0" in call["stdin"]
    assert call["args"][call["args"].index("--model") + 1] == "haiku"

    _exchanges("zero", t["id"], 3)
    assert not titles.start("zero", t["id"])  # the 4th exchange: not yet
    (claude / "answer").write_text("<title>\n\"Thread titles follow the conversation.\"\n</title>\n")
    _exchanges("zero", t["id"], 1)
    assert titles.start("zero", t["id"])
    assert _named("zero", t["id"])["title"] == "Thread titles follow the conversation"

    _exchanges("zero", t["id"], 1)
    assert not titles.start("zero", t["id"])  # the 6th
    _exchanges("zero", t["id"], 9)
    (claude / "answer").write_text("<title>\nTitles, renamed at 5 and 15 exchanges\n</title>\n")
    assert titles.start("zero", t["id"])  # the 15th
    assert _named("zero", t["id"])["title"] == "Titles, renamed at 5 and 15 exchanges"
    _exchanges("zero", t["id"], 1)
    assert not titles.start("zero", t["id"])  # and no more


def test_a_mark_passed_without_naming_names_it_on_the_next_turn(home, claude, monkeypatch):
    monkeypatch.setattr(titles, "_naming", set())
    (claude / "answer").write_text("<title>\nCaught up\n</title>\n")
    t = store.create_thread("zero", "hey")
    _exchanges("zero", t["id"], 6)  # went from 0 to 6 replies without a turn naming it
    assert titles.start("zero", t["id"])
    assert _named("zero", t["id"])["title"] == "Caught up"
    assert len(_calls(claude)) == 1  # once for the marks passed, not once each
    _exchanges("zero", t["id"], 1)
    assert not titles.start("zero", t["id"])


def test_a_title_the_owner_wrote_stays(home, claude, monkeypatch):
    from swim.server import app
    monkeypatch.setattr(titles, "_naming", set())
    t = store.create_thread("zero", "hey")
    TestClient(app).patch(f"/api/ws/zero/threads/{t['id']}", json={"title": "Mine"}, headers=H)
    _exchanges("zero", t["id"], 5)
    assert not titles.start("zero", t["id"])
    assert store.get_thread("zero", t["id"])["title"] == "Mine" and _calls(claude) == []
