"""Browser profiles synced (cookiesync.py): a profile of the owner's browsers, ticked per workspace like an account."""
from fastapi.testclient import TestClient

from swim import access, cookiesync, permissions, server, store
from test_swim import home  # noqa: F401  (the fixture)


def test_a_profile_is_ticked_where_it_is_added_and_goes_where_ticked(home):
    a, b = store.add_workspace(home / "a", "A")["id"], store.add_workspace(home / "b", "B")["id"]
    p = cookiesync.add("Chrome", "Profile 1", "Work", "me@x.example", a)
    assert p["id"] == "chrome-profile-1" and p["name"] == "Work"
    assert store.workspace(a)["browsers"] == [p["id"]] and not store.workspace(b).get("browsers")
    access.grant(b, "browser", [p["id"]], True)
    assert access.table()["browsers"][p["id"]] == {"on": [a, b], "locked": {}}
    assert cookiesync.plan() == [{"id": p["id"], "browser": "Chrome", "profile": "Profile 1", "name": "Work",
                                  "account": "me@x.example", "to": [a, b]}]
    from swim import pilot
    assert "`chrome-profile-1` (Work, me@x.example)" in pilot.prompt(a) and "`swim`" in pilot.prompt(a)
    assert "profile" not in pilot.prompt("zero")  # nothing ticked there: not said

    cookiesync.add("Chrome", "Profile 1", "Work again", "", "zero")  # added again: same id, same ticks
    assert len(cookiesync.profiles()) == 1 and not store.workspace("zero").get("browsers")

    assert cookiesync.synced(p["id"], 42)["synced"] and cookiesync.get(p["id"])["count"] == 42
    was = cookiesync.get(p["id"])["synced"]
    got = cookiesync.synced(p["id"], 0, "the Keychain did not give Chrome's key")
    assert got["error"] and got["synced"] == was  # a sync that failed keeps when the last one went well

    access.grant(a, "browser", [p["id"]], False)
    assert cookiesync.plan()[0]["to"] == [b]  # unticked: the desktop app takes its cookies back out of A
    assert cookiesync.remove(p["id"]) and cookiesync.plan() == [] and store.workspace(b)["browsers"] == []


def test_only_the_owner_and_the_desktop_app_reach_it(home):
    t = store.create_thread("zero", "hi")
    c = TestClient(server.app, headers={"X-Swim": "1"})
    got = c.post("/api/browsers", json={"browser": "Firefox", "profile": "default-release"})
    assert got.status_code == 200 and store.workspace("zero")["browsers"] == ["firefox-default-release"]
    assert c.get("/api/browsers/plan").json()["plan"][0]["to"] == ["zero"]
    assert c.post("/api/browsers/firefox-default-release/synced", json={"count": 3}).json()["count"] == 3
    assert c.post("/api/browsers", json={"browser": "", "profile": "x"}).status_code == 400
    badge = {"X-Swim-Agent": permissions.badge("zero", t["id"])}
    for call in (lambda: c.get("/api/browsers/plan", headers=badge), lambda: c.delete("/api/browsers/firefox-default-release", headers=badge),
                 lambda: c.post("/api/browsers", json={"browser": "Chrome", "profile": "Default"}, headers=badge),
                 lambda: c.post("/api/ws/zero/access", json={"kind": "browser", "ids": ["firefox-default-release"], "on": False}, headers=badge)):
        assert call().status_code == 403
    assert c.delete("/api/browsers/firefox-default-release").json() == {"ok": True}
