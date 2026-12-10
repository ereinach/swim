import shutil
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import auth, focus, store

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


def test_it_picks_what_is_in_focus_and_reads_again_only_when_something_changed(home, monkeypatch):
    hot = store.create_thread("zero", "Invoice from the host is unpaid")
    store.add_message("zero", hot["id"], "Main", "agent", "The invoice is due Friday.")
    old = store.create_thread("zero", "Old work")
    week_ago = (datetime.now().astimezone() - timedelta(days=7)).isoformat(timespec="seconds")
    store.update_thread("zero", old["id"], updated=week_ago)
    asked = []

    def judge(ws, items):
        asked.append(items)
        return [{"id": hot["id"], "why": "Invoice unpaid, due Friday"}, {"id": "made-up", "why": "?"}]
    monkeypatch.setattr(focus, "judge", judge)

    assert focus.check("zero") == 1
    assert "Old work" not in asked[0]  # too old to be read
    assert focus.picked("zero") == {hot["id"]: "Invoice unpaid, due Friday"}  # an id it made up is dropped
    assert focus.check("zero") == 1 and len(asked) == 1  # nothing changed: no model call

    store.add_message("zero", hot["id"], "You", "user", "Paid it.")
    focus.check("zero")
    assert len(asked) == 2

    store.update_thread("zero", hot["id"], archived=True)
    assert focus.count("zero", store.list_threads("zero")) == 0


def test_the_rail_and_the_home_list_are_told(home, monkeypatch):
    from swim.server import app
    t = store.create_thread("zero", "Fix the failing backup")
    monkeypatch.setattr(focus, "judge", lambda ws, items: [{"id": t["id"], "why": "Backups fail"}])
    focus.check("zero")
    c = TestClient(app)
    zero = next(w for w in c.get("/api/state").json()["workspaces"] if w["id"] == "zero")
    assert zero["focus"] == 1 and zero["unread_mail"] == 0
    row = next(r for r in c.get("/api/ws/zero/threads").json() if r["id"] == t["id"])
    assert row["focus"] == "Backups fail"


def test_it_runs_every_hour():
    now = datetime(2026, 11, 18, 10, 0).astimezone()
    assert focus.due("", now)
    assert not focus.due((now - timedelta(minutes=30)).isoformat(), now)
    assert focus.due((now - timedelta(minutes=61)).isoformat(), now)
