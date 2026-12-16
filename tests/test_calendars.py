"""The Calendar panel (calendars.py): Google events read with no model, what each workspace takes, rules, the week."""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import calendars, composio, mailboxes, records, store
from test_swim import H, home  # noqa: F401  (the fixture)

MON = date.today() - timedelta(days=date.today().weekday())
T = lambda d, h: (datetime.combine(MON + timedelta(days=d), datetime.min.time()).replace(hour=h)).astimezone().isoformat()  # noqa: E731


WROTE = []


def google(slug, acc, args):
    if slug in ("GOOGLECALENDAR_CREATE_EVENT", "GOOGLECALENDAR_PATCH_EVENT", "GOOGLECALENDAR_DELETE_EVENT"):
        WROTE.append((slug, acc, args))
        return {"response_data": {"id": "new1"}}
    if slug == "GOOGLECALENDAR_LIST_CALENDARS":
        return {"calendars": [{"id": "primary@x", "summary": "Work", "backgroundColor": "#123456", "accessRole": "owner"},
                              {"id": "shared#holiday", "summary": "Holidays"}]}
    if args["calendarId"] == "shared#holiday":
        return {"items": [{"id": "h1", "iCalUID": "h1@g", "summary": "Holiday", "start": {"date": MON.isoformat()},
                           "end": {"date": (MON + timedelta(days=1)).isoformat()}}]}
    return {"items": [
        {"id": "e1", "iCalUID": "e1@g", "summary": "Acme weekly", "start": {"dateTime": T(1, 10)}, "end": {"dateTime": T(1, 11)},
         "attendees": [{"email": "jane@acme.com", "displayName": "Jane"}, {"email": "me@x", "self": True}], "htmlLink": "https://g/e1"},
        {"id": "e2", "iCalUID": "e2@g", "summary": "Dentist", "start": {"dateTime": T(2, 9)}, "end": {"dateTime": T(2, 10)},
         "description": "<b>Bring</b> the card"},
        {"id": "e3", "summary": "Gone", "status": "cancelled", "start": {"dateTime": T(2, 9)}},
        {"id": "e4", "summary": "Home", "eventType": "workingLocation", "start": {"date": MON.isoformat()}},
    ]}


@pytest.fixture
def cal(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailboxes, "_run", google)
    calendars._live.clear()  # what Google said, kept a few seconds: not from one test to the next
    accounts = [{"id": "ca_1", "app": "googlecalendar", "alias": "@work", "name": "", "status": "ACTIVE"},
                {"id": "ca_2", "app": "googlecalendar", "alias": "@home", "name": "", "status": "ACTIVE"}]
    monkeypatch.setattr(composio, "public", lambda: {"key": True, "user": "u", "accounts": accounts, "seen": ""})
    folder = home / "acme"
    folder.mkdir()
    w = store.add_workspace(folder, "Acme")
    monkeypatch.setattr(composio, "scope", lambda ws: {"googlecalendar": ["ca_1"]} if ws["id"] == w["id"] else {})
    store.update_workspace(w["id"], {"panels": ["calendar"]})
    for a in ("ca_1", "ca_2"):
        calendars.fetch(a)
    return w["id"]


def test_google_events_are_read_and_kept_once_per_account(cal):
    h = calendars.held("ca_1")
    assert [c["name"] for c in h["calendars"]] == ["Work", "Holidays"]
    titles = sorted(e["title"] for e in h["events"])
    assert titles == ["Acme weekly", "Dentist", "Holiday"]  # the cancelled one and the working location are left out
    e = next(e for e in h["events"] if e["title"] == "Dentist")
    assert e["description"] == "Bring the card" and not e["allday"] and e["start"].endswith("09:00")
    assert next(e for e in h["events"] if e["title"] == "Holiday")["allday"]


def test_a_workspace_takes_nothing_until_it_says_so_then_whole_or_by_rule(cal):
    assert not [i for i in calendars.week(cal)["items"] if i["kind"] == "google"]
    calendars.set_mode(cal, "ca_1", "primary@x", "all")
    assert sorted(i["title"] for i in calendars.week(cal)["items"] if i["kind"] == "google") == ["Acme weekly", "Dentist"]
    calendars.set_mode(cal, "ca_1", "primary@x", "rules")
    assert not [i for i in calendars.week(cal)["items"] if i["kind"] == "google"]
    records.create(cal, "calfilter", {"title": "Acme - People", "conditions": [{"field": "domain", "op": "is", "value": "acme.com"}]})
    got = [i for i in calendars.week(cal)["items"] if i["kind"] == "google"]
    assert [i["title"] for i in got] == ["Acme weekly"] and got[0]["by"]
    with pytest.raises(ValueError):
        calendars.set_mode(cal, "ca_2", "primary@x", "all")  # not ticked here
    with pytest.raises(ValueError):
        calendars.set_mode("zero", "ca_1", "primary@x", "rules")  # Zero shows calendars whole


def test_the_accounts_own_calendar_is_taken_whole_until_said_otherwise(cal, monkeypatch):
    real = calendars.held
    def held(acc):
        h = real(acc)
        return {**h, "calendars": [{**c, "primary": c["id"] == "primary@x"} for c in h["calendars"]]}
    monkeypatch.setattr(calendars, "held", held)
    ws = store.workspace(cal)
    assert calendars.mode(ws, "ca_1", "primary@x") == "all"  # its own calendar: on as soon as the account is ticked
    assert calendars.mode(ws, "ca_1", "shared#holiday") == "off"  # a shared one waits to be asked for
    assert sorted(i["title"] for i in calendars.week(cal)["items"] if i["kind"] == "google") == ["Acme weekly", "Dentist"]
    calendars.set_mode(cal, "ca_1", "primary@x", "off")
    assert not [i for i in calendars.week(cal)["items"] if i["kind"] == "google"]


def test_zero_shows_every_calendar_once_in_the_colour_of_the_workspace_that_takes_it(cal):
    calendars.set_mode(cal, "ca_1", "primary@x", "all")
    items = [i for i in calendars.week("zero")["items"] if i["kind"] == "google"]
    assert sorted(i["title"] for i in items) == ["Acme weekly", "Dentist", "Holiday"]  # the shared holiday shows once
    acme = next(i for i in items if i["title"] == "Acme weekly")
    assert acme["workspace"] == cal and acme["colour"] == store.workspace(cal)["colour"]
    assert next(i for i in items if i["title"] == "Holiday")["workspace"] == "zero"
    calendars.set_mode("zero", "ca_2", "shared#holiday", "off")
    calendars.set_mode("zero", "ca_1", "shared#holiday", "off")
    assert "Holiday" not in [i["title"] for i in calendars.week("zero")["items"]]


def test_swim_events_and_due_tasks_are_in_the_week_and_a_series_within_the_day_once_a_day(cal):
    day = (MON + timedelta(days=3)).isoformat()
    records.create(cal, "event", {"title": "Call Paul", "start": f"{day}T10:00", "owner": "you"})
    records.create(cal, "event", {"title": "Standup", "start": f"{MON.isoformat()}T09:00", "rrule": "FREQ=DAILY;COUNT=10", "alert": None})
    records.create(cal, "event", {"title": "Sweep", "start": f"{MON.isoformat()}T08:00", "rrule": "FREQ=HOURLY;COUNT=200", "alert": None, "owner": "agent"})
    records.create(cal, "task", {"title": "Ship it", "due": day})
    items = calendars.week(cal)["items"]
    assert [i["start"] for i in items if i["title"] == "Standup"] == [f"{(MON + timedelta(days=d)).isoformat()}T09:00" for d in range(7)]
    sweep = [i for i in items if i["title"] == "Sweep"]
    assert len(sweep) == 7 and sweep[0]["often"].startswith("16 times") and sweep[1]["often"].startswith("24 times")
    assert any(i["kind"] == "task" and i["start"] == day for i in items)
    assert any(i["kind"] == "swim" and i["title"] == "Call Paul" for i in calendars.week("zero")["items"])
    assert (sweep[0]["who"], sweep[0]["ran"]) == ("Main", "")  # the Agents view: who runs it, and that it never ran
    assert "who" not in next(i for i in items if i["title"] == "Call Paul")
    s = next(r for r in records.find(cal, "event") if r["fields"]["title"] == "Sweep")
    store.write_json(store.state_dir(cal) / "runs" / "calendar.json", {f"series:{s['id']}": {"last": "2026-12-15T09:00:00-05:00"}})
    assert next(i for i in calendars.week(cal)["items"] if i["title"] == "Sweep")["ran"] == "2026-12-15T09:00:00-05:00"
    nxt = calendars.week(cal, (MON + timedelta(days=7)).isoformat())["items"]
    assert [i["start"][:10] for i in nxt if i["title"] == "Standup"] == [(MON + timedelta(days=7 + d)).isoformat() for d in range(3)]


def test_a_proposed_rule_is_tested_then_added_or_dismissed(cal, monkeypatch):
    calendars.set_mode(cal, "ca_1", "primary@x", "rules")
    cands = calendars.candidates(cal)
    assert sorted(e["title"] for e in cands) == ["Acme weekly", "Dentist"]
    acme = next(e for e in cands if e["title"] == "Acme weekly")
    assert not calendars.test(cal, {"title": "x", "conditions": [{"field": "title", "op": "contains", "value": "dentist"}]}, [acme["key"]])["ok"]
    assert calendars.test(cal, {"title": "x", "conditions": [{"field": "guest", "op": "contains", "value": "jane"}]}, [acme["key"]])["ok"]

    class Got:
        need = ""
        proposals = [{"events": [cands.index(acme)], "title": "Acme - Meetings", "match": "all", "why": "The client.",
                      "conditions": [{"field": "domain", "op": "is", "value": "acme.com"}]},
                     {"events": [0, 1], "title": "Everything", "match": "any", "why": "",
                      "conditions": [{"field": "title", "op": "contains", "value": "zzz"}]}]
    from swim import steps
    monkeypatch.setattr(steps, "run", lambda *a, **k: Got)
    assert calendars.suggest(cal) == 1  # the second misses what it was made for, round after round
    card = calendars.suggestions(cal)["cards"][0]
    assert card["title"] == "Acme - Meetings" and card["matches"] == 1
    assert acme["key"] not in [e["key"] for e in calendars.candidates(cal)]  # a card holds it
    calendars.decide(cal, card["id"], "add")
    assert [r["fields"]["title"] for r in records.find(cal, "calfilter")] == ["Acme - Meetings"]
    assert [i["title"] for i in calendars.week(cal)["items"] if i["kind"] == "google"] == ["Acme weekly"]


def test_the_routes_and_the_owner_only_changes(cal):
    from swim.server import app
    c = TestClient(app)
    got = c.get(f"/api/ws/{cal}/calendar", headers=H).json()
    assert got["start"] == MON.isoformat() and got["accounts"][0]["label"] == "@work"
    assert c.put(f"/api/ws/{cal}/calendar/mode", headers=H, json={"account": "ca_1", "calendar": "primary@x", "mode": "all"}).status_code == 200
    assert c.put("/api/calendar/zones", headers=H, json={"zones": ["Europe/Paris"]}).json() == {"zones": ["Europe/Paris"]}
    assert c.put("/api/calendar/zones", headers=H, json={"zones": ["Mars/Base"]}).status_code == 400
    assert calendars.week(cal)["zones"] == ["Europe/Paris"]


def test_the_week_is_read_from_google_when_shown_and_writes_go_to_google(cal, monkeypatch):
    calendars.set_mode(cal, "ca_1", "primary@x", "all")
    calls = []
    monkeypatch.setattr(calendars, "refresh", lambda accs, force=False: False)  # the copy for the rules, read in the background
    real = calendars._events
    monkeypatch.setattr(calendars, "_events", lambda *a: calls.append(a[1]["id"]) or real(*a))
    calendars.week(cal)
    assert calls == ["primary@x"]  # live, and only the calendars the workspace shows
    calendars.week(cal)
    assert calls == ["primary@x"]  # kept a few seconds: a redraw does not ask again
    WROTE.clear()
    day = (MON + timedelta(days=4)).isoformat()
    calendars.create(cal, "ca_1", "primary@x", "Lunch", f"{day}T12:00", f"{day}T13:00")
    slug, acc, a = WROTE[-1]
    assert slug == "GOOGLECALENDAR_CREATE_EVENT" and a["summary"] == "Lunch" and a["start_datetime"].startswith(f"{day}T12:00:00") and a["send_updates"] == "none"
    calendars.week(cal)
    assert calls == ["primary@x", "primary@x"]  # read again after the write
    e = next(i for i in calendars.week(cal)["items"] if i["title"] == "Acme weekly")
    assert e["write"] and e["eid"] == "e1" and e["guestcount"] == 1
    calendars.change(cal, "ca_1", "primary@x", "e1", {"start": f"{day}T15:00", "end": f"{day}T16:30"}, notify=True)
    slug, acc, a = WROTE[-1]
    assert slug == "GOOGLECALENDAR_PATCH_EVENT" and a["event_id"] == "e1" and a["start_time"].startswith(f"{day}T15:00") and a["send_updates"] == "all"
    calendars.change(cal, "ca_1", "primary@x", "h1", {"start": day, "end": day})
    assert WROTE[-1][2]["end_time"] == (MON + timedelta(days=5)).isoformat()  # a whole day ends, for Google, the day after
    calendars.delete(cal, "ca_1", "primary@x", "e1")
    assert WROTE[-1][0] == "GOOGLECALENDAR_DELETE_EVENT" and WROTE[-1][2]["send_updates"] == "none"
    with pytest.raises(ValueError):
        calendars.create(cal, "ca_1", "shared#holiday", "x", day)  # read-only, and off here
    with pytest.raises(ValueError):
        calendars.change(cal, "ca_1", "primary@x", "e1", {"start": f"{day}T15:00", "end": f"{day}T14:00"})


def test_a_calendar_google_does_not_answer_for_shows_its_copy_and_says_so(cal, monkeypatch):
    calendars.set_mode(cal, "ca_1", "primary@x", "all")

    def down(*a):
        raise composio.Offline("offline")
    monkeypatch.setattr(calendars, "_events", down)
    got = calendars.week(cal, (MON + timedelta(days=7)).isoformat())
    calendars._live.clear()
    got = calendars.week(cal)
    assert "Acme weekly" in [i["title"] for i in got["items"]] and got["stale"] == ["@work · Work"]


GRAPH_CALLS = []


def graph(acc, method, url, body=None):
    """Microsoft Graph as Composio's proxy answers it, for an Outlook account."""
    GRAPH_CALLS.append((method, url, body))
    if method != "GET":
        return {"id": "ms-new"} if url.endswith("/events") else {}
    if "/calendars?" in url:
        return {"value": [{"id": "AQ-main", "name": "Calendar", "hexColor": "", "isDefaultCalendar": True, "canEdit": True,
                           "owner": {"name": "Me", "address": "Me@Corp.com"}},
                          {"id": "AQ-birthdays", "name": "Birthdays", "isDefaultCalendar": False, "canEdit": False,
                           "owner": {"address": "me@corp.com"}}]}
    if "AQ-birthdays" in url:
        return {"value": []}
    day = (MON + timedelta(days=1)).isoformat()
    if "skiptoken" not in url:
        return {"value": [
            {"id": "m1", "iCalUId": "m1@ms", "subject": "Board review", "isAllDay": False,
             "start": {"dateTime": f"{day}T15:00:00.0000000", "timeZone": "UTC"}, "end": {"dateTime": f"{day}T16:00:00.0000000", "timeZone": "UTC"},
             "attendees": [{"type": "required", "emailAddress": {"name": "Me", "address": "me@corp.com"}},
                           {"type": "required", "emailAddress": {"name": "Ann", "address": "ann@corp.com"}},
                           {"type": "resource", "emailAddress": {"name": "Room 4", "address": "room4@corp.com"}}],
             "organizer": {"emailAddress": {"name": "Ann", "address": "ann@corp.com"}}, "responseStatus": {"response": "accepted"},
             "onlineMeeting": {"joinUrl": "https://teams.microsoft.com/l/meetup-join/x"}, "webLink": "https://outlook.office365.com/x",
             "isReminderOn": True, "reminderMinutesBeforeStart": 15, "bodyPreview": "Agenda"},
            {"id": "m2", "subject": "Gone", "isCancelled": True, "start": {"dateTime": f"{day}T09:00:00", "timeZone": "UTC"}}],
            "@odata.nextLink": url + "&$skiptoken=2"}
    return {"value": [{"id": "m3", "subject": "Offsite", "isAllDay": True, "start": {"dateTime": f"{day}T00:00:00.0000000", "timeZone": "UTC"},
                       "end": {"dateTime": f"{(MON + timedelta(days=3)).isoformat()}T00:00:00.0000000", "timeZone": "UTC"}}]}


@pytest.fixture
def ms(cal, monkeypatch):
    monkeypatch.setattr(calendars, "_graph", graph)
    accounts = composio.public()["accounts"] + [{"id": "ca_3", "app": "outlook", "alias": "", "name": "", "status": "ACTIVE"}]
    monkeypatch.setattr(composio, "public", lambda: {"key": True, "user": "u", "accounts": accounts, "seen": ""})
    monkeypatch.setattr(composio, "scope", lambda ws: {"googlecalendar": ["ca_1"], "outlook": ["ca_3"]} if ws["id"] == cal else {})
    GRAPH_CALLS.clear()
    calendars.fetch("ca_3")
    return cal


def test_outlook_calendars_are_read_beside_googles_and_its_own_is_taken_whole(ms):
    h = calendars.held("ca_3")
    assert [(c["name"], c["primary"], c["write"], c["address"]) for c in h["calendars"]] == [
        ("Calendar", True, True, "me@corp.com"), ("Birthdays", False, False, "me@corp.com")]
    assert "me@corp.com" in calendars.mine()
    assert sorted(e["title"] for e in h["events"]) == ["Board review", "Offsite"]  # cancelled left out, the next page read
    b = next(e for e in h["events"] if e["title"] == "Board review")
    want = datetime.combine(MON + timedelta(days=1), datetime.min.time()).replace(hour=15, tzinfo=__import__("datetime").timezone.utc)
    assert b["start"] == want.astimezone().strftime("%Y-%m-%dT%H:%M")  # UTC, shown in this computer's zone
    assert [g["address"] for g in b["guests"]] == ["ann@corp.com"]  # not the owner, not the room
    assert b["invited"] and b["me"] == "me@corp.com" and b["reminders"] == [15] and b["meet"].startswith("https://teams.microsoft.com")
    off = next(e for e in h["events"] if e["title"] == "Offsite")
    assert off["allday"] and off["start"] == (MON + timedelta(days=1)).isoformat()
    ws = store.workspace(ms)
    assert calendars.accounts(ws) == ["ca_1", "ca_3"] and calendars.label("ca_3") == "Outlook"
    assert calendars.mode(ws, "ca_3", "AQ-main") == "all" and calendars.mode(ws, "ca_3", "AQ-birthdays") == "off"
    items = [i for i in calendars.week(ms)["items"] if i["kind"] == "google"]
    board = next(i for i in items if i["title"] == "Board review")
    assert board["service"] == "Outlook" and board["write"] and "Offsite" in [i["title"] for i in items]


def test_outlook_writes_go_to_microsoft_graph(ms, monkeypatch):
    monkeypatch.setattr(calendars, "refresh", lambda accs, force=False: False)
    day = (MON + timedelta(days=4)).isoformat()
    GRAPH_CALLS.clear()
    assert calendars.create(ms, "ca_3", "AQ-main", "Lunch", f"{day}T12:00", f"{day}T13:00")["id"] == "ms-new"
    method, url, body = GRAPH_CALLS[-1]
    assert method == "POST" and url.endswith("/calendars/AQ-main/events") and body["subject"] == "Lunch"
    assert body["start"]["timeZone"] == "UTC" and not body["isAllDay"]
    assert datetime.fromisoformat(body["start"]["dateTime"] + "+00:00") == datetime.fromisoformat(f"{day}T12:00").astimezone()
    calendars.change(ms, "ca_3", "AQ-main", "m1", {"title": "Board", "start": day, "end": day})
    method, url, body = GRAPH_CALLS[-1]
    assert method == "PATCH" and url.endswith("/events/m1") and body["subject"] == "Board" and body["isAllDay"]
    assert body["end"]["dateTime"] == f"{(MON + timedelta(days=5)).isoformat()}T00:00:00"  # a whole day ends at the midnight after
    calendars.delete(ms, "ca_3", "AQ-main", "m1")
    assert GRAPH_CALLS[-1][:2] == ("DELETE", calendars.GRAPH + "/events/m1")
    calendars.delete(ms, "ca_3", "AQ-main", "m1", notify=True)
    assert GRAPH_CALLS[-1][:2] == ("POST", calendars.GRAPH + "/events/m1/cancel")  # its guests told
    with pytest.raises(ValueError, match="Outlook lets you see it"):
        calendars.create(ms, "ca_3", "AQ-birthdays", "x", day)
