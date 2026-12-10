"""The line above a workspace's pages when a service refuses a connection (health.py): kept from the routine that met
it, cleared by its next call that goes well, never for a network that is down."""
import pytest
from fastapi.testclient import TestClient

from swim import composio, health, mail, sessions, store
from test_mail import box  # noqa: F401  (the fixture: a Gmail account ticked in Zero)
from test_swim import home  # noqa: F401


def test_a_refusal_is_said_until_a_call_goes_well(box, monkeypatch):
    good = composio._call

    def refuse(*a, **k):
        raise composio.Error("Composio refused (401): the account's token expired", 401)
    monkeypatch.setattr(composio, "_call", refuse)
    with pytest.raises(composio.Error):
        mail.sync("zero")
    got = health.problems("zero")
    assert [(p["account"], p["app"], p["fix"]) for p in got] == [("ca_work", "gmail", "settings")] and "expired" in got[0]["error"]

    def offline(*a, **k):
        raise composio.Offline("Composio could not be reached")
    health.fine("ca_work")
    monkeypatch.setattr(composio, "_call", offline)
    with pytest.raises(composio.Error):
        mail.sync("zero")
    assert health.problems("zero") == []  # the network, not the connection

    monkeypatch.setattr(composio, "_call", refuse)
    with pytest.raises(composio.Error):
        mail.sync("zero")
    monkeypatch.setattr(composio, "_call", good)
    mail.sync("zero")
    assert health.problems("zero") == []


def test_an_account_composio_lists_as_expired(box):
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "EXPIRED"}]})
    other = store.add_workspace(store.home().parent / "acme", "Acme")["id"]
    assert health.problems(other) == []  # not ticked there
    store.update_workspace(other, {"accounts": ["ca_work"]})
    assert [p["name"] for p in health.problems(other)] == ["work"]


def test_a_sign_in_lost_is_fixed_where_it_was_made(home):
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    sessions.report("zero", "linkedin", True)
    store.update_workspace(acme, {"accounts": [sessions.account("zero", "linkedin")]})
    sessions.report(lambi, "linkedin", True)
    assert health.problems(acme) == [] and health.problems(lambi) == []
    sessions.report("zero", "linkedin", False)
    sessions.report(lambi, "linkedin", False, "Signed out of LinkedIn")
    assert [(p["app"], p["fix"]) for p in health.problems("zero")] == [("linkedin", "settings")]
    assert [(p["app"], p["fix"]) for p in health.problems(acme)] == [("linkedin", "settings")]  # Zero's, granted
    assert [(p["app"], p["fix"]) for p in health.problems(lambi)] == [("linkedin", "workspace")]  # its own
    sessions.report("zero", "linkedin", True, "LinkedIn asked to slow down (429)", pushback=True)
    assert health.problems(acme) == []  # a push back slows reading down: nothing to fix
    from swim.server import app
    assert TestClient(app).get(f"/api/ws/{lambi}/health").json()["problems"][0]["error"] == "signed out: sign in again"
