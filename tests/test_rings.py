"""Rings (rings.py): the reminders of the owner's meetings, from Google's reminders and always 2 minutes before."""
from datetime import datetime, timedelta

import pytest

from swim import calendars, composio, mailboxes, rings, store
from test_swim import home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(second=0, microsecond=0)
AT = lambda m: (NOW + timedelta(minutes=m)).isoformat()  # noqa: E731


def google(slug, acc, args):
    if slug == "GOOGLECALENDAR_LIST_CALENDARS":
        return {"calendars": [{"id": "me@x", "summary": "Me", "accessRole": "owner", "primary": True, "defaultReminders": [{"method": "popup", "minutes": 10}]},
                              {"id": "sam@x", "summary": "Sam", "accessRole": "writer"}]}  # a colleague's, followed
    if args.get("calendarId") == "sam@x":  # his own meeting: on his calendar, "self" is him
        return {"items": [{"id": "g", "summary": "Sam <> Patrick", "start": {"dateTime": AT(2)}, "end": {"dateTime": AT(30)},
                           "attendees": [{"email": "sam@x", "self": True, "responseStatus": "accepted"}, {"email": "p@y"}]}]}
    me = {"email": "me@x", "self": True}
    return {"items": [
        {"id": "a", "summary": "Client call", "start": {"dateTime": AT(8)}, "end": {"dateTime": AT(38)}, "reminders": {"useDefault": True},
         "attendees": [me, {"email": "c@acme.com"}], "hangoutLink": "https://meet.google.com/abc"},
        {"id": "b", "summary": "Solo block", "start": {"dateTime": AT(5)}, "end": {"dateTime": AT(60)}},
        {"id": "c", "summary": "Declined", "start": {"dateTime": AT(1)}, "end": {"dateTime": AT(30)},
         "attendees": [{**me, "responseStatus": "declined"}, {"email": "x@y"}]},
        {"id": "d", "summary": "Later sync", "start": {"dateTime": AT(40)}, "end": {"dateTime": AT(70)}, "reminders": {"useDefault": False},
         "attendees": [me, {"email": "z@y"}], "location": "https://acme.zoom.us/j/123"},
    ]}


@pytest.fixture
def rung(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailboxes, "_run", google)
    monkeypatch.setattr(composio, "public", lambda: {"key": True, "user": "u", "seen": "",
                                                    "accounts": [{"id": "ca_1", "app": "googlecalendar", "alias": "@me", "name": "", "status": "ACTIVE"}]})
    calendars._live.clear()
    rings._soon.update(at=0.0, events=None)
    calendars.fetch("ca_1")
    return home


def test_only_meetings_the_owner_is_in_ring_at_their_reminders_and_always_2_minutes_before(rung):
    got = rings.due(NOW)
    assert [r["title"] for r in got] == ["Client call"]  # its default 10-minute reminder came; not the solo block, not the declined
    r = got[0]
    assert r["at"] == 10 and r["join"] == "https://meet.google.com/abc" and r["workspace"] == "zero" and r["in"] == 8
    assert not [x for x in rings.due(NOW + timedelta(minutes=37)) if x["title"] == "Later sync"]  # no reminder of its own: not yet
    later = [x for x in rings.due(NOW + timedelta(minutes=38)) if x["title"] == "Later sync"]
    assert later and later[0]["at"] == 2 and later[0]["join"] == "https://acme.zoom.us/j/123"


def test_dismissed_it_rings_again_2_minutes_before(rung):
    r = rings.due(NOW)[0]
    rings.answer(r["id"], r["at"])
    assert not rings.due(NOW + timedelta(minutes=1))
    again = rings.due(NOW + timedelta(minutes=6))
    assert [x["title"] for x in again] == ["Client call"] and again[0]["at"] == 2
    rings.answer(again[0]["id"], 2)
    assert not [x for x in rings.due(NOW + timedelta(minutes=7)) if x["title"] == "Client call"]


def test_a_ring_belongs_to_the_workspace_whose_calendar_takes_it(rung, monkeypatch):
    folder = rung / "acme"
    folder.mkdir()
    w = store.add_workspace(folder, "Acme")
    monkeypatch.setattr(composio, "scope", lambda ws: {"googlecalendar": ["ca_1"]} if ws["id"] == w["id"] else {})
    store.update_workspace(w["id"], {"panels": ["calendar"]})
    calendars.set_mode(w["id"], "ca_1", "me@x", "all")
    r = rings.due(NOW)[0]
    assert r["workspace"] == w["id"] and r["monday"] <= r["start"][:10]


def test_the_route(rung):
    from fastapi.testclient import TestClient
    from swim.server import app
    from test_swim import H
    c = TestClient(app)
    r = c.get("/api/rings", headers=H).json()[0]
    assert c.post(f"/api/rings/{r['id']}", headers=H, json={"at": r["at"]}).json() == {"ok": True}


def test_rings_are_kept_for_the_minute_until_one_is_answered(rung, monkeypatch):
    """Every page asks every 15 seconds: the calendars' copies are read once a minute, and again once a ring is answered."""
    made = []
    real = rings._made
    monkeypatch.setattr(rings, "_made", lambda now: made.append(now) or real(now))
    r = rings.due(NOW)[0]
    assert rings.due(NOW + timedelta(seconds=20))[0]["id"] == r["id"] and len(made) == 1  # the same minute: kept
    rings.answer(r["id"], r["at"])
    assert not rings.due(NOW + timedelta(seconds=30)) and len(made) == 2  # answered: made again at once
    rings.due(NOW + timedelta(minutes=1))
    assert len(made) == 3  # the next minute
