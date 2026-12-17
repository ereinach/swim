"""The quick bar (quick.py, routes/quick.py): a conversation with Zero, held five minutes after the bar closes, then
archived in Zero; kept as a thread; shown in no list; and Zero's Main writing a task or an event anywhere from it."""
import re
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import agent, history, permissions, quick, records, store
from swim.routes.common import WEB
from test_swim import H, home  # noqa: F401  (the fixture)


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: calls.append(tid) or store.get_thread(wid, tid))
    monkeypatch.setattr(history, "start", lambda wid, tid, again=False: calls.append(("history", tid)) or True)
    return calls


def client():
    from swim.server import app
    return TestClient(app)


def test_the_bar_page_loads_scripts_the_web_app_has(home):
    c = client()
    for path in ("/quick", "/quick/"):
        r = c.get(path)
        assert r.status_code == 200 and "/quick/quick.js" in r.text
    for src in re.findall(r'<script src="/([^"]+)"', (WEB / "quick" / "index.html").read_text()):
        assert (WEB / src).is_file(), src
    for href in re.findall(r'<link rel="stylesheet" href="/([^"]+)"', (WEB / "quick" / "index.html").read_text()):
        assert (WEB / href).is_file(), href


def test_a_conversation_starts_and_is_shown_in_no_list(home, started):  # noqa: F811
    c = client()
    t = c.post("/api/ws/zero/quick", json={"text": "What is waiting on me?"}, headers=H).json()
    assert t["quick"]["closed"] is None and started == [t["id"]]
    assert t["id"] not in [x["id"] for x in c.get("/api/ws/zero/threads").json()]
    assert t["id"] not in [x["id"] for x in c.get("/api/mobile").json()["threads"]]
    assert c.get("/api/ws/zero/quick").json()["thread"]["id"] == t["id"]
    # its agent is told it is in the bar, and how to keep it
    prompt = quick.prompt(store.get_thread("zero", t["id"]))
    assert "quick bar" in prompt and f"/api/ws/zero/quick/{t['id']}/stay" in prompt and f'"origin": "{t["id"]}"' in prompt
    assert quick.prompt(store.create_thread("zero", "a plain thread")) == ""


def test_talking_first_starts_a_conversation_with_no_message(home, started):  # noqa: F811
    t = client().post("/api/ws/zero/quick", json={}, headers=H).json()
    assert t["messages"] == [] and started == []  # nothing for the agent until the owner speaks


def test_closed_it_waits_five_minutes_then_is_archived_in_zero(home, started):  # noqa: F811
    c = client()
    t = c.post("/api/ws/zero/quick", json={"text": "hello"}, headers=H).json()
    c.post(f"/api/ws/zero/quick/{t['id']}/close", headers=H)
    closed = datetime.fromisoformat(store.get_thread("zero", t["id"])["quick"]["closed"])
    # opened again within five minutes: the same conversation comes back
    assert quick.current(closed + timedelta(minutes=4))["id"] == t["id"]
    assert c.post("/api/ws/zero/quick/open", headers=H).json()["thread"]["id"] == t["id"]
    assert store.get_thread("zero", t["id"])["quick"]["closed"] is None
    # closed again, and five minutes pass: archived, with its entry in Zero's history
    quick.close(t["id"])
    later = datetime.fromisoformat(store.get_thread("zero", t["id"])["quick"]["closed"]) + timedelta(minutes=6)
    assert quick.current(later) is None
    assert quick.sweep(later - timedelta(minutes=2)) == []  # not yet
    assert quick.sweep(later) == [t["id"]]
    assert store.get_thread("zero", t["id"])["archived"] is True and ("history", t["id"]) in started
    assert t["id"] in [x["id"] for x in c.get("/api/ws/zero/threads?archived=true").json()]  # findable among the archived


def test_a_new_conversation_closes_the_one_before(home, started):  # noqa: F811
    a = quick.start("first")
    b = quick.start("second")
    assert store.get_thread("zero", a["id"])["quick"]["closed"] and quick.current()["id"] == b["id"]


def test_make_it_a_thread_asks_zero_then_it_stays_in_zero(home, started):  # noqa: F811
    c = client()
    t = c.post("/api/ws/zero/quick", json={"text": "plan the launch"}, headers=H).json()
    got = c.post(f"/api/ws/zero/quick/{t['id']}/keep", headers=H).json()
    last = got["messages"][-1]
    assert last["keep"] is True and started[-1] == t["id"]
    assert quick.ASK_KEEP in agent._said("zero", last)
    # Zero's Main keeps it in Zero: it shows with Zero's threads
    badge = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
    assert c.post(f"/api/ws/zero/quick/{t['id']}/stay", headers=badge).status_code == 200
    assert store.get_thread("zero", t["id"]).get("quick") is None
    assert t["id"] in [x["id"] for x in c.get("/api/ws/zero/threads").json()]


def test_the_bar_is_the_owners(home, started):  # noqa: F811
    t = quick.start("hello")
    badge = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
    c = client()
    assert c.post("/api/ws/zero/quick", json={"text": "x"}, headers=badge).status_code == 403
    assert c.post(f"/api/ws/zero/quick/{t['id']}/keep", headers=badge).status_code == 403


def test_from_the_bar_zero_adds_a_task_or_an_event_anywhere(home, tmp_path, started):  # noqa: F811
    folder = tmp_path / "lambi"
    folder.mkdir()
    ws = store.add_workspace(folder, "Lambi")
    c = client()
    bar = quick.start("add a task to Lambi")
    plain = store.create_thread("zero", "a plain thread")
    task = {"fields": {"title": "Write the pricing page"}}
    from_bar = {**H, "X-Swim-Agent": permissions.badge("zero", bar["id"])}
    from_plain = {**H, "X-Swim-Agent": permissions.badge("zero", plain["id"])}
    assert c.post(f"/api/ws/{ws['id']}/records/task", json=task, headers=from_plain).status_code == 403
    assert c.post(f"/api/ws/{ws['id']}/records/task", json=task, headers=from_bar).status_code == 200
    ev = {"fields": {"title": "Call Paul", "start": "2026-12-01T10:00", "owner": "you"}}
    assert c.post(f"/api/ws/{ws['id']}/records/event", json=ev, headers=from_bar).status_code == 200
    assert [r["fields"]["title"] for r in records.find(ws["id"], "task")] == ["Write the pricing page"]
    # nothing else: no change to a task there, no other record type
    rid = records.find(ws["id"], "task")[0]["id"]
    assert c.patch(f"/api/ws/{ws['id']}/records/task/{rid}", json={"fields": {"status": "done"}}, headers=from_bar).status_code == 403
    # a project's agent never gets this
    other = store.create_thread(ws["id"], "work")
    badge = {**H, "X-Swim-Agent": permissions.badge(ws["id"], other["id"])}
    assert c.post("/api/ws/zero/records/task", json=task, headers=badge).status_code == 403


def test_a_bar_left_open_is_closed_after_an_hour(home, started):  # noqa: F811
    t = quick.start("hello")
    soon = datetime.fromisoformat(t["updated"]) + timedelta(minutes=30)
    assert quick.sweep(soon) == [] and not store.get_thread("zero", t["id"])["quick"]["closed"]
    quick.sweep(soon + timedelta(hours=1))
    assert store.get_thread("zero", t["id"])["quick"]["closed"]  # then archived five minutes after


def test_new_puts_the_one_before_away_for_good(home, started):  # noqa: F811
    c = client()
    t = c.post("/api/ws/zero/quick", json={"text": "hello"}, headers=H).json()
    c.post(f"/api/ws/zero/quick/{t['id']}/close?done=true", headers=H)
    assert c.post("/api/ws/zero/quick/open", headers=H).json()["thread"] is None
    assert quick.sweep() == [t["id"]]


def test_go_to_finds_across_swim_without_a_model(home, tmp_path, started):  # noqa: F811
    from swim import people
    folder = tmp_path / "lambi"
    folder.mkdir()
    ws = store.add_workspace(folder, "Lambi")
    t = store.create_thread(ws["id"], "Pricing page for Lambi")
    old = store.create_thread(ws["id"], "Pricing grid, first try")
    store.update_thread(ws["id"], old["id"], archived=True)
    quick.start("pricing in the bar")  # the bar's own conversation is not listed
    records.create(ws["id"], "task", {"title": "Pricing: three tiers"}, by="you")
    kb = store.state_dir(ws["id"]) / "knowledge"
    kb.mkdir(exist_ok=True)
    (kb / "pricing notes.md").write_text("# Pricing\n")
    p = people.create({"name": "Paul Pricingham", "company": "Acme"}) if hasattr(people, "create") else None
    got = client().get("/api/ws/zero/quick/find", params={"q": "pricing"}, headers=H).json()["found"]
    kinds = [x["kind"] for x in got]
    assert {"thread", "task", "file"} <= set(kinds) and "pricing in the bar" not in [x["label"] for x in got]
    first = next(x for x in got if x["kind"] == "thread")
    assert first["label"] == "Pricing page for Lambi" and first["go"] == f"#/w/{ws['id']}/t/{t['id']}"  # open before archived
    assert next(x for x in got if x["kind"] == "file")["go"] == f"#/w/{ws['id']}/knowledge/pricing%20notes.md"
    if p:
        assert next(x for x in got if x["kind"] == "person")["go"] == f"#/w/zero/people/{p['id']}"
    # every word must be there; a workspace by its name
    assert client().get("/api/ws/zero/quick/find", params={"q": "pricing zebra"}, headers=H).json()["found"] == []
    assert client().get("/api/ws/zero/quick/find", params={"q": "lam"}, headers=H).json()["found"][0]["kind"] == "workspace"


def test_the_keys_are_picked_in_settings(home):  # noqa: F811
    c = client()
    assert c.get("/api/ws/zero/quick/keys").json()["keys"] == "Alt+Space"
    assert c.put("/api/preferences", json={"quick_keys": "Control+Space"}, headers=H).status_code == 200
    assert c.get("/api/ws/zero/quick/keys").json()["keys"] == "Control+Space"
    for bad in ("Space", "K", "Alt+Shift", "Alt+Space; rm -rf"):
        assert c.put("/api/preferences", json={"quick_keys": bad}, headers=H).status_code == 400, bad
    assert c.get("/api/ws/zero/quick/keys").json()["keys"] == "Control+Space"
    assert c.put("/api/preferences", json={"quick_keys": "Command+Shift+K"}, headers=H).status_code == 200


def test_files_go_with_the_first_and_the_next_message(home, started):  # noqa: F811
    c = client()
    up = c.post("/api/ws/zero/uploads?name=shot.png", content=b"png", headers={**H, "Content-Type": "image/png"}).json()
    t = c.post("/api/ws/zero/quick", json={"text": "", "files": [up["id"]]}, headers=H).json()
    assert t["messages"][0]["files"][0]["id"] == up["id"] and started == [t["id"]]
    up2 = c.post("/api/ws/zero/uploads?name=docs_a.md", content=b"# a", headers=H).json()
    t = c.post(f"/api/ws/zero/threads/{t['id']}/messages", json={"text": "and this", "files": [up2["id"]]}, headers=H).json()
    assert t["messages"][-1]["files"][0]["name"] == "docs_a.md"


def test_the_last_conversations_are_listed_and_one_is_taken_up_again(home, started):  # noqa: F811
    c = client()
    a = quick.start("first")
    quick.archive(a["id"])
    b = quick.start("second")
    quick.stay(b["id"])
    quick.start("")  # talking first: no message, not listed
    d = quick.start("now")  # held in the bar: not listed
    store.create_thread("zero", "a plain thread")
    got = c.get("/api/ws/zero/quick/recent", headers=H).json()["recent"]
    assert [x["id"] for x in got] == [b["id"], a["id"]]
    assert got[0]["kept"] is True and got[1]["kept"] is False and got[1]["archived"] is True
    # taken up again: no longer archived, open in the bar, and the one held before is put away
    t = c.post(f"/api/ws/zero/quick/{a['id']}/resume", headers=H).json()["thread"]
    assert t["id"] == a["id"] and t["archived"] is False and t["quick"]["closed"] is None
    assert quick.current()["id"] == a["id"] and store.get_thread("zero", d["id"])["quick"]["closed"]
    assert c.post(f"/api/ws/zero/quick/{b['id']}/resume", headers=H).status_code == 404  # kept: a thread of Zero now
