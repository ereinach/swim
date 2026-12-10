import shutil
from datetime import datetime, timedelta

import pytest

from swim import auth, dashboard, records, store

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    store.init()
    return tmp_path


def at(d):
    return d.isoformat(timespec="seconds")


def test_a_reply_counts_from_its_start_or_from_the_message_it_answers_capped():
    now = datetime.now().astimezone().replace(microsecond=0)
    t0 = now - timedelta(hours=10)
    t = {"messages": [
        {"role": "user", "time": at(t0)},
        {"role": "agent", "time": at(t0 + timedelta(minutes=20))},  # no start: from the message it answers
        {"role": "user", "time": at(t0 + timedelta(hours=1))},
        {"role": "agent", "time": at(t0 + timedelta(hours=6))},  # answered five hours later: capped
        {"role": "user", "time": at(t0 + timedelta(hours=7))},
        {"role": "agent", "time": at(t0 + timedelta(hours=8)), "started": at(t0 + timedelta(hours=7, minutes=50))},
    ], "run": {"started": at(now - timedelta(minutes=5))}}
    took = [(b - a).total_seconds() / 60 for a, b in dashboard.spans(t, now)]
    assert took == [20, 180, 10, 5]


def test_time_is_cut_into_the_cells_of_the_period():
    start = datetime(2026, 11, 12).astimezone()
    sp = [(start + timedelta(minutes=50), start + timedelta(hours=2, minutes=10))]
    assert dashboard.cells(sp, start, 4, dashboard.HOUR) == [600, 3600, 600, 0]
    now = start + timedelta(hours=15)
    assert dashboard.period("yesterday", now) == (start - dashboard.DAY, 24, dashboard.HOUR)
    first, n, size = dashboard.period("year", now)
    assert first + n * size == start + dashboard.DAY and n == 52


class Afternoon(datetime):
    """The clock at 3 p.m. today, so "today" holds the reply whatever time the tests run."""

    @classmethod
    def now(cls, tz=None):
        return datetime.now(tz).replace(hour=15, minute=0, second=0, microsecond=0)


def test_the_overview_has_every_workspace_with_its_time_and_counts(home, monkeypatch):
    monkeypatch.setattr(dashboard, "datetime", Afternoon)
    noon = Afternoon.now().astimezone().replace(hour=12)
    t = store.create_thread("zero", "Plan the week")
    t["messages"].append({"id": 2, "who": "Main", "role": "agent", "text": "Done.", "time": at(noon),
                          "started": at(noon - timedelta(minutes=30))})
    store.save_thread(t)
    records.create("zero", "task", {"title": "Call Paul"})
    records.create("zero", "task", {"title": "Old one", "status": "done"})
    store.write_knowledge("zero", "notes.md", "# Notes")
    d = dashboard.overview("today")
    zero = d["workspaces"][0]
    assert zero["id"] == "zero" and zero["num"] == "00" and len(zero["cells"]) == 24
    assert zero["seconds"] == 1800 and d["seconds"] == zero["seconds"]
    assert zero["counts"] | {"people": 0, "agents": 0} == {"threads": 1, "tasks": 1, "people": 0, "knowledge": 1, "agents": 0}
    assert d["total"]["tasks"] == 1 and [r["key"] for r in d["ranges"]][-1] == "year"


def test_screen_time_keeps_each_minute_once_and_out_of_git(home):
    noon = datetime.now().astimezone().replace(hour=12, minute=0, second=0, microsecond=0)
    for m in (0, 0, 1, 61):  # two windows open on the same minute count once
        dashboard.seen("zero", noon + timedelta(minutes=m))
    start = noon.replace(hour=0)
    assert dashboard.screen(start, 24, dashboard.HOUR)["zero"][12:14] == [120, 60]
    assert "screen/" in (store.state_dir("zero") / ".gitignore").read_text()
    with pytest.raises(KeyError):
        dashboard.seen("nowhere")
    zero = dashboard.overview("today")["workspaces"][0]
    assert zero["screen_seconds"] == 180 and len(zero["screen"]) == 24


def test_a_workspace_dashboard_shows_only_that_workspace(home):
    w = store.add_workspace(home / "acme", name="Acme")
    store.create_thread(w["id"], "Ship it")
    store.write_knowledge("zero", "notes.md", "# Notes")
    every = dashboard.overview("today")
    assert [r["id"] for r in every["workspaces"]] == ["zero", w["id"]]
    one = dashboard.overview("today", w["id"])
    assert [r["id"] for r in one["workspaces"]] == [w["id"]]
    assert one["total"]["threads"] == 1 and one["total"]["knowledge"] == 0
    assert set(one["total"]) == {"threads", "tasks", "knowledge", "people", "agents"}
    with pytest.raises(KeyError):
        dashboard.overview("today", "nowhere")
