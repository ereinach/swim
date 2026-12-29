"""H2H (h2h.py): replies prepared for the people of a workspace. Composio, the step and the agent's turn are faked:
nothing reaches a real mailbox, and nothing is ever sent."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import agent, composio, compose, h2h, habits, mail, people, records, settings, solicit, store
from test_swim import H, home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)
MAIL = []
VERDICTS = {}


def gm(mid, sender, subject, hours=1, thread=None, text="Can we meet on Tuesday?"):
    return {"messageId": mid, "threadId": thread or f"t{mid}", "sender": sender, "to": "Me <me@work.com>",
            "subject": subject, "messageText": text, "labelIds": ["INBOX"], "payload": {"headers": [{"name": "From", "value": sender}]},
            "messageTimestamp": (NOW - timedelta(hours=hours)).isoformat()}


@pytest.fixture
def box(home, monkeypatch):
    """A project that reads a Gmail account, Ada linked to it in People, the step and the agent's turn faked."""
    MAIL[:] = []
    VERDICTS.clear()
    started, judged = [], []

    def call(method, path, body=None, query=None):
        slug, args = path.rsplit("/", 1)[-1], (body or {}).get("arguments", {})
        if slug == "GMAIL_FETCH_EMAILS":
            if args["query"].startswith(("in:sent", "is:unread")):
                return {"successful": True, "data": {"messages": []}}
            return {"successful": True, "data": {"messages": MAIL}}
        if slug == "GMAIL_LIST_LABELS":
            return {"successful": True, "data": {"labels": []}}
        return {"successful": False, "error": "not in this test"}

    def judge(wid, cands):
        judged.append([c["address"] for c in cands])
        return {c["msg"]: {"reply": True, "why": "asks for a time"} | VERDICTS.get(c["address"], {}) for c in cands}
    monkeypatch.setattr(composio, "_call", call)
    monkeypatch.setattr(solicit, "soon", lambda acc, app: False)
    monkeypatch.setattr(h2h, "judge", judge)
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append((wid, tid)))
    settings.set_key("COMPOSIO_API_KEY", "ak_test")
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"}]})
    (home / "proj").mkdir()
    wid = store.add_workspace(home / "proj", "Proj")["id"]
    store.update_workspace(wid, {"accounts": ["ca_work"]})
    people.create({"name": "Ada", "emails": ["ada@client.com"], "workspaces": [wid]})
    people.create({"name": "Bob", "emails": ["bob@else.com"]})  # in People, linked to no workspace
    return {"wid": wid, "started": started, "judged": judged}


def on(wid, hours_ago=10):
    h2h.turn(wid, "drafts", NOW - timedelta(hours=hours_ago))


def go(wid, now=None):
    mail.fetch("ca_work", "gmail", NOW)
    return h2h.run(wid, 4747, now or NOW)


def test_off_until_the_owner_moves_the_slider(box):
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "A time to meet")]
    assert go(box["wid"]) == 0 and not box["judged"] and not box["started"]
    assert h2h.level(store.workspace(box["wid"])) == "off"


def test_a_reply_is_asked_for_someone_linked_to_the_workspace(box):
    wid = box["wid"]
    on(wid)
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "A time to meet"), gm("2", "Bob <bob@else.com>", "Hello"),
               gm("3", "Sales <sales@agency.io>", "Grow your leads")]
    assert go(wid) == 1 and box["judged"] == [["ada@client.com"]]
    (w, tid), = box["started"]
    t = store.get_thread(wid, tid)
    assert w == wid and t["mail"] and t["title"] == "Reply to Ada: A time to meet"
    first = t["messages"][0]
    assert first["who"] == h2h.WHO and first["pending"] and f"reply: {t['mail']}" in first["text"]
    assert "never send it" in first["text"] and "Can we meet on Tuesday?" in first["text"]
    assert t["h2h"]["name"] == "Ada" and not t["h2h"]["ready"]
    assert go(wid) == 0 and len(box["started"]) == 1  # looked at once: never asked twice for the same message


def test_nothing_from_before_it_was_turned_on(box):
    wid = box["wid"]
    on(wid, hours_ago=1)
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "An old question", hours=5)]
    assert go(wid) == 0 and not box["judged"]


def test_a_mail_that_calls_for_no_reply_gets_none(box):
    wid = box["wid"]
    on(wid)
    VERDICTS["ada@client.com"] = {"reply": False, "why": "only thanks"}
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "Thanks!")]
    assert go(wid) == 0 and not box["started"]
    VERDICTS.clear()
    assert go(wid) == 0 and len(box["judged"]) == 1  # settled: the step is not asked again


def test_a_new_message_goes_to_the_thread_already_about_the_conversation(box):
    wid = box["wid"]
    on(wid)
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "A time to meet", hours=3, thread="t1")]
    go(wid)
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "A time to meet", hours=3, thread="t1"),
               gm("2", "Ada <ada@client.com>", "A time to meet", hours=1, thread="t1", text="Or Wednesday?")]
    assert go(wid) == 1
    assert [tid for _, tid in box["started"]][0] == [tid for _, tid in box["started"]][1]
    t = store.get_thread(wid, box["started"][0][1])
    assert len(t["messages"]) == 2 and "Or Wednesday?" in t["messages"][1]["text"]


def test_at_most_so_many_an_hour(box, monkeypatch):
    wid = box["wid"]
    monkeypatch.setattr(h2h, "PER_HOUR", 2)
    on(wid)
    MAIL[:] = [gm(str(n), "Ada <ada@client.com>", f"Question {n}") for n in range(4)]
    assert go(wid) == 2
    assert go(wid) == 0  # the same hour: the rest waits
    assert go(wid, NOW + timedelta(hours=2)) == 2


def test_the_habits_hear_of_it(box):
    wid = box["wid"]
    on(wid)
    r = records.create(wid, "habit", {"title": "Log it", "when": "mail.waiting", "match": "Ada", "do": "tell", "what": "Ada wrote", "on": True})
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "A time to meet")]
    go(wid)
    assert any(e["fields"]["title"] == "Log it" for e in records.find(wid, "event")) and r


def test_ready_once_the_turn_leaves_a_card_and_gone_once_it_is_sent(box):
    wid = box["wid"]
    on(wid)
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "A time to meet")]
    go(wid)
    tid = box["started"][0][1]
    c = TestClient(__import__("swim.server", fromlist=["app"]).app)
    assert c.get("/api/h2h/ready", headers=H).json()["ready"] == []
    with store.lock:
        t = store.get_thread(wid, tid)
        h2h.ended(t, {})  # a turn that wrote no email: nothing is ready
        assert not t["h2h"]["ready"]
        h2h.ended(t, {"emails": [{"to": "ada@client.com", "body": "Tuesday works."}]})
        store.save_thread(t)
    (r,) = c.get("/api/h2h/ready", headers=H).json()["ready"]
    assert r["thread"] == tid and r["name"] == "Ada" and r["workspace"] == wid
    rows = c.get(f"/api/ws/{wid}/mail", headers=H).json()["conversations"]
    assert [x["draft"] for x in rows if x["from"] == "Ada"] == [tid]
    assert next(x for x in c.get(f"/api/ws/{wid}/threads", headers=H).json() if x["id"] == tid)["reply_ready"]
    with store.lock:
        t = store.get_thread(wid, tid)
        h2h.gone(t)
        store.save_thread(t)
    assert c.get("/api/h2h/ready", headers=H).json()["ready"] == []


def test_only_the_levels_built_and_never_in_zero(box):
    wid = box["wid"]
    for bad in ("routine", "auto"):
        with pytest.raises(h2h.Error):
            h2h.turn(wid, bad)
    with pytest.raises(h2h.Error):
        h2h.turn("zero", "drafts")
    c = TestClient(__import__("swim.server", fromlist=["app"]).app)
    assert c.patch(f"/api/ws/{wid}", json={"h2h": "auto"}, headers=H).status_code == 400
    assert c.patch(f"/api/ws/{wid}", json={"h2h": "drafts"}, headers=H).json()["h2h"] == "drafts"
    since = store.workspace(wid)["h2h_since"]
    c.patch(f"/api/ws/{wid}", json={"h2h": "drafts"}, headers=H)
    assert store.workspace(wid)["h2h_since"] == since  # already on: its start does not move
    assert c.patch(f"/api/ws/{wid}", json={"h2h": "off"}, headers=H).json()["h2h"] == "off"


def test_ready_is_kept_until_the_pulse_names_the_workspace(box, monkeypatch):
    wid = box["wid"]
    on(wid)
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "A time to meet")]
    go(wid)
    tid = box["started"][0][1]
    assert h2h.ready(wid) == []
    asked = []
    heads = store.thread_heads
    monkeypatch.setattr(store, "thread_heads", lambda w, shared=False: asked.append(w) or heads(w, shared))
    assert h2h.ready(wid) == [] and asked == []  # nothing announced: the kept answer, no thread read
    h2h.pulse.changed("zero")  # Zero's mail or settings: not this workspace's threads
    assert h2h.ready(wid) == [] and asked == []
    with store.lock:  # a thread's file written: the pulse names the workspace
        t = store.get_thread(wid, tid)
        h2h.ended(t, {"emails": [{"to": "ada@client.com", "body": "Tuesday works."}]})
        store.save_thread(t)
    assert [r["thread"] for r in h2h.ready(wid)] == [tid] and asked == [wid]
