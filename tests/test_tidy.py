import shutil
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import auth, store, tidy

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command: it would be a real, billed call
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    return tmp_path


def _rested(text, reply="Done: the page is built.", **changes):
    """A thread an agent answered in, a day ago."""
    t = store.create_thread("zero", text)
    store.add_message("zero", t["id"], "Main", "agent", reply)
    t = store.get_thread("zero", t["id"])
    day_ago = (datetime.now().astimezone() - timedelta(days=1)).isoformat(timespec="seconds")
    return store.update_thread("zero", t["id"], messages=[{**m, "pending": False} for m in t["messages"]],
                               updated=day_ago, **changes)


def test_it_runs_once_a_night_and_on_waking_after_the_hour():
    at = lambda h, d=12: datetime(2026, 11, d, h, 0).astimezone()
    assert tidy.due("", at(10))
    assert not tidy.due(at(4, 12).isoformat(), at(10))  # ran this night
    assert tidy.due(at(23, 11).isoformat(), at(10))  # asleep at 4:00: runs on waking
    assert not tidy.due(at(23, 11).isoformat(), at(2))  # not yet 4:00


def test_finished_threads_are_offered_to_be_archived_and_the_rest_left_alone(home, monkeypatch):
    done = _rested("Build the page")
    open_ = _rested("Pick a colour", reply="Blue or green?")
    fresh = _rested("Just now")
    store.update_thread("zero", fresh["id"], updated=store.now())
    waiting = _rested("Waits", needs_you=True)
    asked = []

    def judge(ws, said):
        asked.append(said)
        return ("Blue or green?" not in said, "The page is built.")
    monkeypatch.setattr(tidy, "judge", judge)

    assert tidy.check("zero") == 1
    assert len(asked) == 2  # the fresh thread and the one waiting on the owner are not read
    assert store.get_thread("zero", done["id"])["suggest_archive"] == "The page is built."
    assert "suggest_archive" not in store.get_thread("zero", open_["id"])
    assert "suggest_archive" not in store.get_thread("zero", waiting["id"])

    assert tidy.check("zero") == 0 and len(asked) == 2  # nothing said since: not read again
    from swim.server import app
    rows = {t["id"]: t for t in TestClient(app).get("/api/ws/zero/threads").json()}
    assert rows[done["id"]]["suggest_archive"] == "The page is built." and rows[open_["id"]]["suggest_archive"] == ""
