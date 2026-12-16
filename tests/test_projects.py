"""Projects: a workspace that lives under Zero."""
import pytest

from swim import store


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))  # never the owner's own Swim
    store.init()


def _two(tmp_path):
    a = store.add_workspace(tmp_path / "alpha", "Alpha")
    b = store.add_workspace(tmp_path / "beta", "Beta")
    return a["id"], b["id"]


def test_a_project_takes_no_number_and_graduates_back(tmp_path):
    a, b = _two(tmp_path)
    assert [w["num"] for w in store.workspaces()] == ["00", "01", "02"]
    store.update_workspace(a, {"under": "zero"})
    assert store.is_project(a) and not store.is_project(b) and not store.is_project("zero")
    assert [(w["id"], w["num"]) for w in store.workspaces()] == [("zero", "00"), (b, "01"), (a, "0a")]
    store.update_workspace(a, {"name": "Alpha 2"})  # another change leaves it a project
    assert store.is_project(a)
    store.update_workspace(a, {"under": ""})
    assert not store.is_project(a) and "under" not in store.workspace(a)
    assert [w["num"] for w in store.workspaces()] == ["00", "01", "02"]


def test_a_project_wears_its_workspace_colour(tmp_path):
    a, b = _two(tmp_path)
    own = store.workspace(a)["colour"]
    assert own and store.workspace("zero")["colour"] is None
    store.update_workspace(a, {"under": "zero"})
    assert store.workspace(a)["colour"] is None  # Zero's neutral palette, never a colour of its own
    store.update_workspace(a, {"under": b})
    assert store.workspace(a)["colour"] == store.workspace(b)["colour"]
    store.update_workspace(a, {"under": ""})
    assert store.workspace(a)["colour"] == own  # graduated, its own again


def test_what_cannot_be_a_project(tmp_path):
    a, b = _two(tmp_path)
    with pytest.raises(ValueError):
        store.update_workspace("zero", {"under": "zero"})
    with pytest.raises(ValueError):
        store.update_workspace(a, {"under": a})
    with pytest.raises(ValueError):
        store.update_workspace(a, {"under": "nowhere"})
    store.update_workspace(b, {"accounts": ["ca_1"]})
    with pytest.raises(ValueError, match="no accounts"):
        store.update_workspace(b, {"under": "zero"})
    store.update_workspace(a, {"under": "zero"})
    with pytest.raises(ValueError, match="no accounts"):  # nor ticked later
        store.update_workspace(a, {"accounts": ["ca_1"]})
    assert not store.workspace(a).get("accounts")


def test_only_the_owner_moves_one_and_zero_lists_it(tmp_path, monkeypatch):
    import shutil

    from fastapi.testclient import TestClient

    from swim import auth, permissions, server
    real = shutil.which
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else real(name, *a, **kw))
    a, _ = _two(tmp_path)
    t = store.create_thread(a, "Hello")
    with TestClient(server.app) as c:
        badge = {"X-Swim-Agent": permissions.badge(a, t["id"]), "X-Swim": "1"}
        assert c.patch(f"/api/ws/{a}", json={"under": "zero"}, headers=badge).status_code == 403
        assert c.patch(f"/api/ws/{a}", json={"under": "zero"}, headers={"X-Swim": "1"}).status_code == 200
        one = next(w for w in c.get("/api/state").json()["workspaces"] if w["id"] == a)
        assert one["under"] == "zero" and one["num"] == "0a" and one["open"] == 1 and one["latest"]


def test_a_project_runs_with_what_zero_has(tmp_path):
    from swim import access, permissions, settings
    a, b = _two(tmp_path)
    store.update_workspace("zero", {"accounts": ["ca_1"], "connections": ["c1"]})
    store.update_workspace(a, {"model": "opus", "tools": {"Bash": "deny"}, "off": ["knowledge"]})  # its own, from before
    permissions.set_global("Bash", "allow")
    store.update_workspace(a, {"under": "zero"})
    ws = store.workspace(a)
    assert ws.get("accounts") is None and ws["model"] == "opus"  # its own file is as it was: the mail reads this one
    run = store.inherited(ws)
    assert run["accounts"] == ["ca_1"] and run["connections"] == ["c1"] and run["model"] == "" and run["id"] == a
    assert store.perimeter(a) == "zero" and store.perimeter(b) == b
    assert permissions.resolve(ws, "Bash") == "allow"  # Zero's, the global ones
    assert settings.effective(ws)["model"] == settings.effective(store.workspace("zero"))["model"]
    assert store.part_on(a, "knowledge") and store.people_on(a) and store.general(a) is None
    assert not store.people_on(b) and store.general(b) == set()
    with pytest.raises(ValueError, match="takes its access"):
        access.grant(a, "account", ["ca_1"], True)
    store.update_workspace(a, {"under": ""})  # graduated: its own count again
    back = store.workspace(a)
    assert store.inherited(back) is back and permissions.resolve(back, "Bash") == "deny" and not store.part_on(a, "knowledge")


def test_a_project_lives_in_any_workspace(tmp_path):
    from swim import permissions, rename
    a, b = _two(tmp_path)
    c = store.add_workspace(tmp_path / "gamma", "Gamma")["id"]
    store.update_workspace(b, {"people": True, "tools": {"Bash": "deny"}, "model": "opus", "general": ["skill:x"]})
    store.update_workspace(a, {"under": b})
    store.update_workspace(c, {"under": "zero"})
    assert [(w["id"], w["num"]) for w in store.workspaces()] == [("zero", "00"), (b, "01"), (a, "1a"), (c, "0a")]
    ws = store.workspace(a)
    run = store.inherited(ws)
    assert store.perimeter(a) == b and run["model"] == "opus" and store.people_on(a) and store.general(a) == {"skill:x"}
    assert permissions.resolve(ws, "Bash") == "deny"
    permissions.set_workspace(a, "Read", "allow")  # "always allow" in a project is its workspace's
    assert store.workspace(b)["tools"]["Read"] == "allow" and not store.workspace(a).get("tools")
    with pytest.raises(ValueError, match="project itself"):  # never a project in a project
        store.update_workspace(c, {"under": a})
    with pytest.raises(ValueError, match="projects of its own"):
        store.update_workspace(b, {"under": "zero"})
    store.update_workspace(a, {"name": "Alpha 2"})  # another change leaves it where it is
    assert store.workspace(a)["under"] == b
    cfg = store._load_config()  # its workspace's slug renamed: the project follows
    next(e for e in cfg["workspaces"] if e["id"] == b)["rename"] = "beta-new"
    store.write_json(store._config_path(), cfg)
    assert rename.apply() == []
    assert store.workspace(a)["under"] == "beta-new" and store.perimeter(a) == "beta-new"
    store.remove_workspace("beta-new")  # its workspace gone: a workspace again, on the rail
    assert not store.is_project(a) and store.workspace(a)["num"] == "01"


def test_a_project_is_signed_in_as_its_workspace(tmp_path):
    from swim import cookiesync, signins
    a, b = _two(tmp_path)
    p = cookiesync.add("Chrome", "Profile 1", "Work", "", b)
    cookie = {"name": "sid", "value": "1", "domain": ".venn.ca", "path": "/", "expires": 9, "httpOnly": True, "secure": True, "sameSite": "Lax"}
    signins.share(b, "https://app.venn.ca/login")
    signins.put(b, "venn.ca", [cookie], [], "mac")
    assert cookiesync.plan()[0]["to"] == [b] and set(signins.plan()) == {b}
    store.update_workspace(a, {"under": b})
    assert sorted(cookiesync.plan()[0]["to"]) == sorted([a, b])  # the synced profile goes to its browser too
    assert signins.plan()[a] == signins.plan()[b] and signins.load(a, "venn.ca")["cookies"]  # one file, its workspace's
    assert signins.sharers(a) == [b, a] and not (store.state_dir(a) / "runs" / "browser").exists()
    assert signins.put(a, "venn.ca", [{**cookie, "value": "2"}], [], "mac")["rev"] == 2  # changed in the project's browser
    assert signins.load(b, "venn.ca")["cookies"][0]["value"] == "2"
    store.update_workspace(a, {"under": ""})  # graduated: taken back out, as an untick is
    assert cookiesync.plan()[0]["to"] == [b] and set(signins.plan()) == {b}
    assert p["id"]
