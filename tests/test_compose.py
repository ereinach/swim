"""Emails an agent writes for the owner (compose.py): the block, the owner's edits, Save draft and Send."""
from fastapi.testclient import TestClient

from swim import agent, compose, mail, permissions, store
from test_swim import H, home  # noqa: F401  (the fixture)

BLOCK = """Here is the draft.

```email
to: Jean-Sébastien Bouchard <js@example.com>, ana@example.com
cc: jc@example.com
subject: MRC : grille tarifaire
from: work

Salut JS,

Deux questions.
```

Cut the second if you like."""


def test_an_email_block_is_kept_on_the_message():
    body, emails = compose.parse_email(BLOCK)
    assert "```" not in body and body.startswith("Here is the draft.") and body.endswith("Cut the second if you like.")
    e = emails[0]
    assert e["to"] == ["Jean-Sébastien Bouchard <js@example.com>", "ana@example.com"] and e["cc"] == ["jc@example.com"]
    assert e["subject"] == "MRC : grille tarifaire" and e["from"] == "work" and e["body"] == "Salut JS,\n\nDeux questions."
    assert compose.parse_email("No mail here.") == ("No mail here.", None)
    assert compose.bare(e["to"]) == ["js@example.com", "ana@example.com"]


def test_the_owner_saves_a_draft_then_sends_as_edited(home, monkeypatch):  # noqa: F811
    went = []

    class Box:
        @staticmethod
        def draft(*a):
            went.append(("draft", *a))

        @staticmethod
        def compose(*a):
            went.append(("send", *a))

    monkeypatch.setitem(mail.SERVICES, "gmail", Box)
    monkeypatch.setattr(compose, "mailboxes", lambda wid: [{"id": "ca_1", "app": "gmail", "name": "me@example.com", "alias": "perso"},
                                                          {"id": "ca_2", "app": "gmail", "name": "me@work.example", "alias": "work"}])
    t = store.create_thread("zero", "Write to JS")
    t = agent._finish("zero", t["id"], BLOCK)
    m = t["messages"][-1]
    assert m["emails"][0]["subject"] == "MRC : grille tarifaire" and t["needs_you"]
    with TestClient(app()) as c:
        at = f"/api/ws/zero/threads/{t['id']}/emails"
        agent_h = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        assert c.post(at, json={"message": m["id"], "do": "send"}, headers=agent_h).status_code == 403  # never an agent
        r = c.post(at, json={"message": m["id"], "do": "draft", "subject": "MRC : la grille"}, headers=H)
        assert r.status_code == 200, r.text
        assert went[-1] == ("draft", "ca_2", ["js@example.com", "ana@example.com"], ["jc@example.com"], [], "MRC : la grille", "Salut JS,\n\nDeux questions.")
        e = next(x for x in r.json()["messages"] if x["id"] == m["id"])["emails"][0]
        assert e["drafted"] and e["account"] == "ca_2" and e["subject"] == "MRC : la grille" and not r.json()["needs_you"]
        r = c.post(at, json={"message": m["id"], "do": "send", "account": "ca_1", "to": "js@example.com", "body": "Salut JS !"}, headers=H)
        assert went[-1] == ("send", "ca_1", ["js@example.com"], ["jc@example.com"], [], "MRC : la grille", "Salut JS !")
        assert next(x for x in r.json()["messages"] if x["id"] == m["id"])["emails"][0]["sent"]
        assert c.post(at, json={"message": m["id"], "do": "send"}, headers=H).status_code == 400  # it has gone
        assert c.post(at, json={"message": m["id"], "do": "send", "item": 3}, headers=H).status_code == 404


def test_the_owner_writes_a_new_email_without_a_thread(home, monkeypatch):  # noqa: F811
    went = []

    class Box:
        draft = staticmethod(lambda *a: went.append(("draft", *a)))
        compose = staticmethod(lambda *a: went.append(("send", *a)))

    monkeypatch.setitem(mail.SERVICES, "gmail", Box)
    monkeypatch.setattr(compose, "mailboxes", lambda wid: [{"id": "ca_1", "app": "gmail", "name": "me@example.com", "alias": ""}])
    with TestClient(app()) as c:
        body = {"do": "send", "to": "Ana <ana@example.com>", "subject": " Hi  there ", "body": "Hello"}
        assert c.post("/api/ws/zero/emails", json=body, headers={**H, "X-Swim-Agent": "x"}).status_code == 403
        assert c.post("/api/ws/zero/emails", json=body, headers=H).status_code == 200
        assert went[-1] == ("send", "ca_1", ["ana@example.com"], [], [], "Hi there", "Hello")
        assert c.post("/api/ws/zero/emails", json={**body, "do": "draft"}, headers=H).status_code == 200 and went[-1][0] == "draft"
        assert c.post("/api/ws/zero/emails", json={**body, "to": ""}, headers=H).status_code == 400


def app():
    from swim.server import app as a
    return a


def test_later_keeps_the_email_and_the_clock_sends_it(home, monkeypatch):  # noqa: F811
    from datetime import datetime, timedelta
    went = []

    class Box:
        @staticmethod
        def compose(*a):
            went.append(a)

    monkeypatch.setattr(compose, "mailboxes", lambda wid: [{"id": "c1", "app": "gmail", "name": "", "alias": ""}])
    monkeypatch.setitem(mail.SERVICES, "gmail", Box)
    _, emails = compose.parse_email("```email\nto: a@b.c\nsubject: S\nlater: 2030-01-02T08:00\n\nHi\n```")
    assert emails[0]["later"] == "2030-01-02T08:00"
    assert "later" not in compose.parse_email("```email\nto: a@b.c\nlater: soon\n\nHi\n```")[1][0]
    t = store.create_thread("zero", "x")
    t["messages"].append({"id": 99, "role": "agent", "who": "Main", "text": "", "emails": emails})
    store.save_thread(t)
    import pytest
    with pytest.raises(ValueError):
        compose.go("zero", t["id"], 99, 0, "later", {}, "c1", "2000-01-01T08:00")
    at = (datetime.now() + timedelta(hours=1)).isoformat(timespec="minutes")
    compose.go("zero", t["id"], 99, 0, "later", {"body": "Edited"}, "c1", at)
    assert not went and compose.due("zero") == 0
    assert compose.due("zero", datetime.now().astimezone() + timedelta(hours=2)) == 1
    assert went[0][-1] == "Edited"
    e = store.get_thread("zero", t["id"])["messages"][-1]["emails"][0]
    assert e["sent"] and "scheduled" not in e


def test_later_for_a_new_email_and_a_linkedin_reply(home, monkeypatch):  # noqa: F811
    from datetime import datetime, timedelta
    went, outbox = [], []

    class Box:
        @staticmethod
        def compose(*a):
            went.append(a)

    monkeypatch.setattr(compose, "mailboxes", lambda wid: [{"id": "c1", "app": "gmail", "name": "", "alias": ""}])
    monkeypatch.setitem(mail.SERVICES, "gmail", Box)
    monkeypatch.setattr(mail, "send", lambda *a: outbox.append(a))
    at = (datetime.now() + timedelta(hours=1)).isoformat(timespec="minutes")
    compose.write("zero", "later", {"to": "a@b.c", "subject": "S", "body": "Hi"}, "c1", at)
    t = store.create_thread("zero", "x")
    t["messages"].append({"id": 5, "role": "agent", "who": "Main", "text": "", "emails": [{"to": [], "cc": [], "bcc": [], "subject": "", "body": "Yo", "reply": "k", "channel": "linkedin", "with": "Ana"}]})
    store.save_thread(t)
    compose.go("zero", t["id"], 5, 0, "later", {}, "", at)
    assert not went and not outbox and compose.due("zero") == 0
    assert compose.due("zero", datetime.now().astimezone() + timedelta(hours=2)) == 2
    assert went[0][-1] == "Hi" and outbox[0][-1] == "Yo"


def test_edits_in_a_card_are_kept_on_the_message_and_told_to_the_agent(home, monkeypatch):  # noqa: F811
    """Two cards, both edited, only the first saved as a draft: the second keeps its edits too, and the agent hears both."""
    monkeypatch.setitem(mail.SERVICES, "gmail", type("Box", (), {"draft": staticmethod(lambda *a: None), "compose": staticmethod(lambda *a: None)}))
    monkeypatch.setattr(compose, "mailboxes", lambda wid: [{"id": "ca_1", "app": "gmail", "name": "me@example.com", "alias": "work"}])
    t = store.create_thread("zero", "Two emails")
    t = agent._finish("zero", t["id"], BLOCK + "\n\n" + BLOCK.replace("Salut JS", "Bonjour Ana"))
    m = t["messages"][-1]
    assert len(m["emails"]) == 2
    with TestClient(app()) as c:
        at = f"/api/ws/zero/threads/{t['id']}/emails"
        agent_h = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        assert c.post(at, json={"message": m["id"], "item": 1, "do": "edit", "body": "x"}, headers=agent_h).status_code == 403
        r = c.post(at, json={"message": m["id"], "item": 0, "do": "draft", "body": "Salut JS, une question."}, headers=H)
        assert r.status_code == 200, r.text
        r = c.post(at, json={"message": m["id"], "item": 1, "do": "edit", "subject": "La grille", "body": "Bonjour Ana, merci."}, headers=H)
        assert r.status_code == 200, r.text
    mine = lambda: next(x for x in store.get_thread("zero", t["id"])["messages"] if x["id"] == m["id"])["emails"]  # noqa: E731
    e0, e1 = mine()
    assert e0["body"] == "Salut JS, une question." and e0["drafted"] and e0["edited"]
    assert e1["body"] == "Bonjour Ana, merci." and e1["subject"] == "La grille" and e1["edited"] and not e1.get("drafted")
    assert e1["written"]["body"] == "Bonjour Ana,\n\nDeux questions."  # the agent's text, for Undo
    t = store.get_thread("zero", t["id"])
    said = compose.told(t)
    assert "Salut JS, une question." in said and "Bonjour Ana, merci." in said and "subject: La grille" in said
    assert "saved as a draft" in said and "neither sent nor saved" in said
    store.save_thread(t)
    assert compose.told(store.get_thread("zero", t["id"])) == ""  # told once per change
    with TestClient(app()) as c:  # Undo: back to the agent's text, nothing more to tell
        assert c.post(f"/api/ws/zero/threads/{t['id']}/emails", json={"message": m["id"], "item": 1, "do": "undo"}, headers=H).status_code == 200
    e1 = mine()[1]
    assert e1["body"] == "Bonjour Ana,\n\nDeux questions." and e1["subject"] == "MRC : grille tarifaire" and "edited" not in e1 and "written" not in e1
