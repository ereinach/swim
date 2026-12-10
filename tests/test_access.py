"""Access: which workspace may use an account, a connection or a key. Composio is faked (test_composio)."""
import pytest
from fastapi.testclient import TestClient

from swim import access, composio, permissions, rename, sessions, settings, store
from test_composio import LISTING, api  # noqa: F401  (the fixture)
from test_swim import H, home  # noqa: F401  (the fixture)


def test_ticks_go_through_one_gate_that_knows_the_rules(home, api):
    a = store.add_workspace(home / "a", "A")["id"]
    composio.refresh()
    assert access.grant(a, "account", ["ca_work", "ca_home"], True)["accounts"] == ["ca_work", "ca_home"]
    assert access.grant(a, "account", ["ca_work"], False)["accounts"] == ["ca_home"]
    with pytest.raises(ValueError, match="Reconnect it first"):  # expired: not ticked until it works again
        access.grant(a, "account", ["ca_home", "ca_slack"], True)
    assert store.workspace(a)["accounts"] == ["ca_home"]  # all or none
    with pytest.raises(ValueError, match="no such account"):
        access.grant(a, "account", ["ca_gone"], True)
    store.update_workspace(a, {"accounts": ["ca_home", "ca_slack", "ca_gone"]})  # ticked before it broke, or since removed
    assert access.grant(a, "account", ["ca_slack", "ca_gone"], False)["accounts"] == ["ca_home"]  # may always be unticked

    settings.set_key("OPENAI_API_KEY", "sk-1234567890")
    assert access.grant(a, "key", ["OPENAI_API_KEY"], True)["keys"] == ["OPENAI_API_KEY"]
    with pytest.raises(ValueError, match="Never given to an agent"):
        access.grant(a, "key", ["COMPOSIO_API_KEY"], True)
    conn = settings.add_connection("Resend", "https://mcp.resend.com", "", "", [])
    cid = settings.connections()[0]["id"]
    assert conn and access.grant(a, "connection", [cid], True)["connections"] == [cid]

    t = access.table()
    assert t["accounts"]["ca_home"] == {"on": [a], "locked": {}}
    assert t["accounts"]["ca_slack"] == {"on": [], "locked": {"zero": "Reconnect it first", a: "Reconnect it first"}}
    assert t["keys"]["COMPOSIO_API_KEY"]["locked"] == {"zero": "Never given to an agent", a: "Never given to an agent"}
    assert t["keys"]["OPENAI_API_KEY"] == {"on": [a], "locked": {}} and t["connections"][cid] == {"on": [a], "locked": {}}


def test_an_account_connected_from_a_workspace_is_its_own(home, api):
    a, b = store.add_workspace(home / "a", "A")["id"], store.add_workspace(home / "b", "B")["id"]
    composio.refresh()
    composio.connect("notion", home=a)  # the sign-in is started from A's Preferences
    LISTING["items"].append({"id": "ca_new", "toolkit": {"slug": "notion"}, "status": "ACTIVE", "state": {"val": {}}})
    try:
        composio.refresh()
        assert composio.homes() == {"ca_new": a}
        assert store.workspace(a)["accounts"] == ["ca_new"] and not store.workspace("zero").get("accounts")  # ticked there, not in Zero
        mine = next(x for x in access.accounts()["accounts"] if x["id"] == "ca_new")
        assert mine["home"] == a
        assert access.table()["accounts"]["ca_new"] == {"on": [a], "locked": {"zero": "Connected from A: it stays its own",
                                                                              b: "Connected from A: it stays its own"}}
        with pytest.raises(ValueError, match="stays its own"):
            access.grant(b, "account", ["ca_new"], True)
        access.grant(a, "account", ["ca_new"], False)
        composio.refresh()
        assert store.workspace(a)["accounts"] == []  # unticked by the owner: it stays off

        rename.ask(a, "alpha")  # the slug changes: the account follows its workspace
        rename.apply()
        assert composio.homes() == {"ca_new": "alpha"}
    finally:
        LISTING["items"].pop()


def test_a_sign_in_with_no_id_claims_the_next_account_of_its_app(home, api, monkeypatch):
    a = store.add_workspace(home / "a", "A")["id"]
    composio.refresh()
    real = composio._call
    monkeypatch.setattr(composio, "_call", lambda m, p, b=None, query=None: {"redirect_url": "https://connect.composio.dev/link/lk_1"}
                        if p.endswith("/link") else real(m, p, b, query))
    composio.connect("notion", "notes", home=a)
    LISTING["items"].append({"id": "ca_n", "toolkit": {"slug": "notion"}, "alias": "notes", "status": "ACTIVE", "state": {"val": {}}})
    try:
        composio.refresh()
        assert composio.homes() == {"ca_n": a} and store.workspace(a)["accounts"] == ["ca_n"]
    finally:
        LISTING["items"].pop()


def test_accounts_are_listed_by_identity(home):
    who = access.identity
    assert who({"alias": "@acme.example", "name": "sam@acme.example"}) == "acme"
    assert who({"alias": "@acme", "name": ""}) == "acme"
    assert who({"alias": "", "name": "sam@paloma.example"}) == "paloma"
    assert who({"alias": "", "name": "jdoe@gmail.com"}) == who({"alias": "@jdoe", "name": ""}) == "jdoe"
    assert who({"alias": "work", "name": "me@home.com"}) == "work"  # the owner's label wins
    assert who({"alias": "jdoe@gmail", "name": "jdoe@gmail.com"}) == "jdoe"  # a label typed as half an address
    assert who({"alias": "", "name": ""}) == "" and who({"alias": "", "name": "Owner", "web": True}) == ""


def test_web_sessions_follow_their_own_rules(home):
    a, b = store.add_workspace(home / "a", "A")["id"], store.add_workspace(home / "b", "B")["id"]
    sessions.report("zero", "linkedin", True)
    sessions.report(b, "linkedin", True)
    zeros, bs = sessions.account("zero", "linkedin"), sessions.account(b, "linkedin")
    t = access.table()["accounts"]
    assert t[zeros] == {"on": ["zero"], "locked": {"zero": "Zero's own sign-in", b: "B is signed in to it itself"}}
    assert t[bs]["on"] == [b] and set(t[bs]["locked"]) == {"zero", a, b}
    assert access.grant(a, "account", [zeros], True)["accounts"] == [zeros]
    with pytest.raises(ValueError, match="stays its own"):
        access.grant(a, "account", [bs], True)


def test_only_the_owner_ticks(home, api):
    from swim import server
    composio.refresh()
    t = store.create_thread("zero", "hello")
    with TestClient(server.app) as c:
        body = {"kind": "account", "ids": ["ca_work"], "on": True}
        assert c.post("/api/ws/zero/access", json=body, headers={**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}).status_code == 403
        assert c.patch("/api/ws/zero", json={"accounts": ["ca_work"]}, headers=H).status_code == 200  # no longer a way in
        assert not store.workspace("zero").get("accounts")
        assert c.post("/api/ws/zero/access", json=body, headers=H).json() == {"ok": True}
        assert c.post("/api/ws/zero/access", json={**body, "kind": "folder"}, headers=H).status_code == 400
        state = c.get("/api/state").json()
        assert state["access"]["accounts"]["ca_work"]["on"] == ["zero"]
        assert {a["id"]: a["group"] for a in state["settings"]["accounts"]["accounts"]} == {"ca_home": "home", "ca_work": "work", "ca_slack": ""}
