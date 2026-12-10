"""Call routes: where a recorded call goes, learned from the owner's Right and Fix. Composio, agents and the model are faked."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from swim import agent, callroutes, calls, records, steps, store
from test_calls import NOW, granola  # noqa: F401  (the fixture)
from test_swim import H, home  # noqa: F401

NOTES = ('<meeting id="x" title="Strategy call">\n<known_participants>\nSam Doe (note creator) from Acme '
         '(sam@acme.example), Kim Lee from Paloma (kim@paloma.example), Jane\n</known_participants>')


def test_participants_leave_the_owner_out():
    assert callroutes.participants(NOTES) == [{"name": "Kim Lee", "address": "kim@paloma.example"}, {"name": "Jane", "address": ""}]


def _project(tmp_path, name):
    return store.add_workspace(tmp_path / name, name)["id"]


def _take(granola, now=NOW):
    calls.look(4747, now)
    return calls.look(4747, now + timedelta(minutes=15))[0]


def test_a_route_sends_the_call_and_one_that_keeps_it_in_zero_saves_the_turn(granola, tmp_path):
    notes, started = granola
    life = _project(tmp_path, "Life")
    records.create("zero", "route", {"title": "Taxes - Life", "conditions": [{"field": "said", "op": "contains", "value": "taxes"}], "to": [life]})
    tid = _take(granola)
    t = store.get_thread("zero", tid)
    assert t["messages"][0]["call"]["routes"][0]["to"] == [life] and f"(`{life}`)" in t["messages"][0]["text"]
    assert started == [("zero", tid)]  # Main still reads it, to add what the route misses
    for r in records.find("zero", "route"):
        records.update("zero", "route", r["id"], {"to": ["zero"]})
    store.write_json(calls._path(), {})  # the same call again, as new
    started.clear()
    tid = _take(granola, NOW + timedelta(hours=1))
    assert store.get_thread("zero", tid)["messages"][0]["call"]["stayed"] and started == []


def test_route_type_refuses_what_does_not_fit(home):
    with pytest.raises(records.Refused):
        records.create("zero", "route", {"title": "x", "conditions": [{"field": "who", "value": "Kirk"}], "to": ["zero", "nowhere"]})
    with pytest.raises(records.Refused):
        records.create("zero", "route", {"title": "x", "conditions": [{"field": "who", "value": "Kirk"}], "to": ["nowhere"]})


def test_fix_teaches_a_route_tested_on_the_other_calls(granola, tmp_path, monkeypatch):
    notes, started = granola
    life, brief = _project(tmp_path, "Life"), _project(tmp_path, "Brief")
    tid = _take(granola)
    rules = iter([  # first too broad for the other call the owner sorted, then narrow enough
        callroutes.Proposal(title="Everything", match="all", conditions=[callroutes.Condition(field="said", op="contains", value="due")], why=""),
        callroutes.Proposal(title="Taxes - Life", match="all", conditions=[callroutes.Condition(field="said", op="contains", value="taxes")], why="Taxes are life."),
    ])
    monkeypatch.setattr(steps, "run", lambda sig, ws, **kw: type("R", (), {"route": next(rules)})())
    callroutes._keep("other", {"who": [], "address": [], "domain": [], "title": ["Brief"], "said": ["The brief is due Friday."]}, [brief])
    learn = callroutes._learn
    monkeypatch.setattr(callroutes, "_learn", lambda tid: None)  # run below, not in the background
    from swim.server import app
    c = TestClient(app)
    r = c.post(f"/api/calls/{tid}/route", headers=H, json={"to": [life]})
    assert r.status_code == 200 and r.json()["messages"][-1]["text"].startswith("This call also concerns Life")
    assert started[-1] == ("zero", tid)  # Main is asked to send it there too
    learn(tid)
    p = store.get_thread("zero", tid)["messages"][0]["call"]["proposal"]
    assert p["rule"]["title"] == "Taxes - Life" and p["rule"]["to"] == [life]
    assert c.post(f"/api/calls/{tid}/proposal", headers=H, json={"do": "add"}).status_code == 200
    made = records.find("zero", "route")
    assert len(made) == 1 and made[0]["fields"]["origin"] == [tid]
    assert callroutes.matched(callroutes.fields(store.get_thread("zero", tid)["messages"][0]["call"]))[0]["to"] == [life]


def test_right_on_a_call_the_routes_already_sent_learns_nothing(granola, tmp_path):
    life = _project(tmp_path, "Life")
    records.create("zero", "route", {"title": "Taxes", "conditions": [{"field": "said", "op": "contains", "value": "taxes"}], "to": [life]})
    tid = _take(granola)
    store.update_thread("zero", tid, started=[{"workspace": life, "id": "x"}])  # Main sent it there
    t = callroutes.verdict(tid, [life], 4747)
    assert t["messages"][0]["call"]["proposal"] is None and len(t["messages"]) == 1


def test_owner_edits_or_rewords_a_proposed_route(granola, tmp_path, monkeypatch):
    life, brief = _project(tmp_path, "Life"), _project(tmp_path, "Brief")
    tid = _take(granola)
    asked = []
    monkeypatch.setattr(steps, "run", lambda sig, ws, **kw: (asked.append(kw["feedback"]), type("R", (), {"route": callroutes.Proposal(
        title="Taxes - Life", match="all", conditions=[callroutes.Condition(field="said", op="contains", value="taxes")], why="")})())[1])
    callroutes._keep("other", {"who": [], "address": [], "domain": [], "title": ["Brief"], "said": ["The brief is due Friday."]}, [brief])
    monkeypatch.setattr(callroutes.threading, "Thread", lambda target, args, **kw: type("T", (), {"start": lambda self: target(*args)})())
    monkeypatch.setattr(agent, "start", lambda *a: None)
    from swim.server import app
    c = TestClient(app)
    c.post(f"/api/calls/{tid}/route", headers=H, json={"to": [life]})
    # their own version: too broad, kept with why, and may still be added
    r = c.post(f"/api/calls/{tid}/proposal", headers=H, json={"do": "edit", "rule": {"title": "Due", "match": "any",
               "conditions": [{"field": "said", "op": "contains", "value": "due"}, {"field": "title", "op": "is", "value": "  "}]}})
    p = r.json()["messages"][0]["call"]["proposal"]
    assert p["edited"] and not p["test"]["ok"] and "Brief" in p["test"]["why"] and len(p["rule"]["conditions"]) == 1
    assert c.post(f"/api/calls/{tid}/proposal", headers=H, json={"do": "edit", "rule": {"title": "x", "conditions": []}}).status_code == 400
    # in words: the step is asked again, with what they said and the rule before
    r = c.post(f"/api/calls/{tid}/proposal", headers=H, json={"do": "revise", "asked": "only the taxes"})
    p = store.get_thread("zero", tid)["messages"][0]["call"]["proposal"]
    assert p["rule"]["title"] == "Taxes - Life" and p["asked"] == "only the taxes" and "only the taxes" in asked[-1] and "due" in asked[-1]
    assert c.post(f"/api/calls/{tid}/proposal", headers=H, json={"do": "add"}).status_code == 200
    assert c.post(f"/api/calls/{tid}/proposal", headers=H, json={"do": "revise", "asked": "again"}).status_code == 400


def test_a_route_kept_is_checked_as_the_owner_edits_it(granola, tmp_path):
    life, brief = _project(tmp_path, "Life"), _project(tmp_path, "Brief")
    callroutes._keep("a", {"who": [], "address": [], "domain": [], "title": ["Brief"], "said": ["The brief is due Friday."]}, [brief])
    from swim.server import app
    c = TestClient(app)
    rule = {"title": "Due", "match": "all", "conditions": [{"field": "said", "op": "contains", "value": "due"}]}
    assert c.post("/api/calls/routes/check", headers=H, json={**rule, "to": [brief]}).json() == {"ok": True, "why": "", "matches": 1}
    moved = c.post("/api/calls/routes/check", headers=H, json={**rule, "to": [life]}).json()
    assert not moved["ok"] and "Brief" in moved["why"]
    assert not c.post("/api/calls/routes/check", headers=H, json={**rule, "conditions": [], "to": [life]}).json()["ok"]


def test_owner_patches_a_route(granola, tmp_path):
    life, brief = _project(tmp_path, "Life"), _project(tmp_path, "Brief")
    made = records.create("zero", "route", {"title": "x", "conditions": [{"field": "who", "op": "is", "value": "Kirk"}], "to": [life]}, by="you")
    from swim.server import app
    c = TestClient(app)
    r = c.patch(f"/api/ws/zero/records/route/{made['id']}", headers=H, json={"fields": {"title": "y", "match": "any", "to": [brief],
                "conditions": [{"field": "title", "op": "contains", "value": "brief"}], "why": "w"}})
    assert r.status_code == 200
    f = records.find("zero", "route")[0]["fields"]
    assert f["to"] == [brief] and f["conditions"][0]["value"] == "brief" and len(f["conditions"]) == 1 and f["match"] == "any"
