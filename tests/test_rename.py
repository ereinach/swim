import shutil
from datetime import datetime

import pytest

from swim import auth, dashboard, guardian, people, records, rename, store

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    store.init()
    store.add_workspace(tmp_path / "lambi", "Lambi")
    return tmp_path


def test_a_slug_is_checked_and_can_be_cancelled(home):
    store.add_workspace(home / "other", "Other")
    with pytest.raises(ValueError, match="lowercase"):
        rename.ask("lambi", "Lambi App")
    with pytest.raises(ValueError, match="taken"):
        rename.ask("lambi", "other")
    with pytest.raises(ValueError, match="Zero"):
        rename.ask("zero", "home")
    assert rename.ask("lambi", "lambi-app") == "lambi-app"
    assert store.workspace("lambi")["rename"] == "lambi-app"
    with pytest.raises(ValueError, match="taken"):
        rename.ask("other", "lambi-app")  # waiting for Lambi
    rename.ask("lambi", "")
    assert store.workspace("lambi")["rename"] == ""


def test_the_rename_follows_the_slug_everywhere(home):
    origin = store.create_thread("zero", "Start Lambi's onboarding")
    t = store.create_thread("lambi", "Build the onboarding", origin=origin["id"])
    records.create("lambi", "task", {"title": "Ship it"})
    p = people.create({"name": "Marie Curie"})
    people.log([p["id"]], "Talked about the launch", workspace="lambi")
    now = datetime.now().astimezone()
    dashboard.seen("lambi", now)
    store.update_workspace("lambi", {"guardian": guardian.clean({"on": True, "why": "rest", "hours": 1})})
    guardian.snooze("lambi", 15, "Ship it", now)

    rename.ask("lambi", "lambi-app")
    assert rename.apply() == []

    ids = [w["id"] for w in store.workspaces()]
    assert "lambi-app" in ids and "lambi" not in ids
    w = store.workspace("lambi-app")
    assert w["name"] == "Lambi" and w["rename"] == "" and w["guardian"]["why"] == "rest"
    assert store.get_thread("lambi-app", t["id"])["workspace"] == "lambi-app"
    assert [r["workspace"] for r in records.find("lambi-app", "task")] == ["lambi-app"]
    assert store.get_thread("zero", origin["id"])["started"] == [{"workspace": "lambi-app", "id": t["id"]}]
    assert people.get(p["id"])["workspaces"] == ["lambi-app"]
    assert [i["workspace"] for i in people.interactions()] == ["lambi-app"]
    assert people.find(ws="lambi-app")["total"] == 1
    assert guardian.today("lambi-app", now)["minutes"] == 1
    assert [s["leave_when"] for s in guardian._snoozes("lambi-app", now.date())] == ["Ship it"]  # the snooze followed too


def test_a_rename_waits_while_a_thread_runs(home):
    t = store.create_thread("lambi", "Working")
    store.update_thread("lambi", t["id"], run={"started": store.now()})
    rename.ask("lambi", "lambi-app")
    assert rename.apply() == ["lambi → lambi-app: a thread is running; it is renamed at the next start"]
    assert store.workspace("lambi")["rename"] == "lambi-app"
    store.update_thread("lambi", t["id"], run=None)
    assert rename.apply() == [] and store.workspace("lambi-app")


def test_a_folder_moved_then_added_again_gets_its_slug_back(home):
    t = store.create_thread("lambi", "Build the onboarding")
    records.create("lambi", "task", {"title": "Ship it"})
    (home / "lambi").rename(home / "lambi-moved")
    cfg = store._load_config()  # as Swim did before it knew a moved folder: a second slug, the old one left behind
    cfg["workspaces"].append({"id": "lambi-2", "path": str(home / "lambi-moved")})
    store.write_json(store._config_path(), cfg)
    store.update_workspace("lambi-2", {"name": "Lambi"})
    other = store.create_thread("lambi-2", "Made since")

    assert rename.apply() == []
    ids = [w["id"] for w in store.workspaces()]
    assert "lambi" in ids and "lambi-2" not in ids
    assert [e["id"] for e in store._load_config()["workspaces"]].count("lambi") == 1
    assert store.workspace("lambi")["path"] == str(home / "lambi-moved")
    assert store.get_thread("lambi", t["id"])["workspace"] == "lambi"
    assert store.get_thread("lambi", other["id"])["workspace"] == "lambi"  # the one made under the second slug too
    assert [r["workspace"] for r in records.find("lambi", "task")] == ["lambi"]
