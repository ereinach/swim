"""Chats (chats.py): a chat channel's messages placed one by one by the step, and each project seeing only its span.
The model is faked; no mailbox is called."""
import re
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import access, chats, mail, people, records, routing, sessions, sources, store
from test_swim import H, home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)
ME = {"urn": "urn:li:fsd_profile:ME", "name": "Owner", "url": "https://www.linkedin.com/in/owner/"}
GUI = {"urn": "urn:li:fsd_profile:GUI", "name": "Guillaume", "url": "https://www.linkedin.com/in/guillaume/"}
CID = "urn:li:msg_conversation:(urn:li:fsd_profile:ME,2-gui)"


def conv(hours):
    return {"id": CID, "url": "https://www.linkedin.com/messaging/thread/2-gui/", "title": "", "last": (NOW - timedelta(hours=hours)).isoformat(),
            "unread": 1, "people": [GUI]}


def msg(mid, text, hours, me=False):
    """`hours` before now, read as half-minutes: a fetch looks back an hour before the last one, so messages come in order within it."""
    return {"id": f"urn:li:msg_message:(urn:li:fsd_profile:ME,{mid})", "conversation": CID, "date": (NOW - timedelta(seconds=hours * 30)).isoformat(),
            "from": ME if me else GUI, "text": text, "me": me}


def push(*ms):
    sessions.push("zero", "linkedin", ME, [conv(0)], list(ms))


@pytest.fixture
def two(home):
    """Zero reads LinkedIn; Alpha (project A) and Bravo (project B, about the cinoche film) are granted it. Guillaume is
    linked to both in People."""
    a = store.add_workspace(home / "alpha", "Alpha")["id"]
    b = store.add_workspace(home / "bravo", "Bravo")["id"]
    sessions.report("zero", "linkedin", True)
    sessions.switch("zero", "linkedin", True)
    acc = sessions.account("zero", "linkedin")
    for w in (a, b):
        access.grant(w, "account", [acc], True)
    g = people.create({"name": "Guillaume", "links": ["https://linkedin.com/in/guillaume"]})
    people.update(g["id"], {"workspaces": [a, b]})
    return {"a": a, "b": b, "acc": acc}


def fake(monkeypatch, a, b, also=None):
    """The model: cinoche is Bravo's, launch and budget Alpha's, the rest nobody's. `also` adds verdicts by text."""
    asked = []

    def propose(ws, workspaces, conversations):
        asked.append(conversations)
        out = []
        for label, flag, text in re.findall(r"^  (c\d+\.m\d+) \S+ \S+ \S+( NEW| \[placed in: [^\]]*\]): (.*)$", conversations, re.M):
            low = text.lower()
            to = [b] if "cinoche" in low or "shoot" in low else [a] if "launch" in low or "budget" in low else []
            if (also or {}).get(text) is not None:
                to = also[text]
            elif flag != " NEW":
                continue
            out.append({"message": label, "workspaces": to, "why": "fake"})
        return out
    monkeypatch.setattr(chats, "propose", propose)
    return asked


def rows(wid):
    mail.sync(wid)
    return {r["key"]: r for r in mail.inbox(wid)}


def texts(wid, ck):
    mail.sync(wid)
    return [m["body"] for m in mail.conversation(wid, ck, read=False, whole=True)["messages"]]


def test_a_project_sees_only_its_exchange(two, monkeypatch):
    a, b, acc = two["a"], two["b"], two["acc"]
    asked = fake(monkeypatch, a, b)
    ck = mail.key(acc, CID)
    # Monday: Guillaume writes about cinoche, the owner answers
    push(msg("1", "Are you free for the cinoche shoot?", 72), msg("2", "Yes, the shoot works for me", 71, me=True))
    mail.sync("zero")
    assert not rows(a) and not rows(b)  # not placed yet: in no project
    assert rows("zero")[ck]["why"] == "contact"  # Zero sees it meanwhile
    assert routing.place(acc) == 2
    assert "Guillaume (linked to: " in asked[0] and "alpha" in asked[0].split("\n\n")[0]  # People as context
    assert rows(b)[ck]["count"] == 1 and not rows(a)  # Bravo: the exchange (its one message from Guillaume)
    assert ck not in rows("zero")  # taken by a project: no longer in Zero's Inbox
    assert texts(b, ck) == ["Are you free for the cinoche shoot?", "Yes, the shoot works for me"]  # the owner's reply too
    # Thursday: dinner. Zero only; Bravo's view does not grow
    push(msg("3", "Dinner at mine on Thursday?", 48))
    assert routing.place(acc) == 1
    assert texts(b, ck) == ["Are you free for the cinoche shoot?", "Yes, the shoot works for me"]
    assert rows(b)[ck]["count"] == 1 and rows(b)[ck]["snippet"].startswith("Are you free")
    assert rows("zero")[ck]["count"] == 2 and len(texts("zero", ck)) == 3  # Zero: the whole conversation
    # later, the other project
    push(msg("4", "About the launch date of Alpha", 24), msg("5", "Will send it tomorrow", 23, me=True))
    assert routing.place(acc) == 2
    assert texts(a, ck) == ["About the launch date of Alpha"]
    assert "Dinner" not in " ".join(texts(a, ck) + texts(b, ck))
    assert "[placed in: bravo]" in asked[-1] or "[placed in: none]" in asked[-1]  # the messages before, as context
    # the step may join an earlier message to the exchange: the owner's "Will send it" goes with Alpha's launch
    fake(monkeypatch, a, b, also={"Will send it tomorrow": [a]})
    push(msg("6", "And the budget?", 22))
    assert routing.place(acc) == 1
    assert texts(a, ck) == ["About the launch date of Alpha", "Will send it tomorrow", "And the budget?"]
    # every reader gives Bravo its span only: the page, a message, a pointer, the route an agent reads
    with pytest.raises(KeyError):
        mail.message(b, mail.key(acc, msg("3", "", 0)["id"]))
    assert "Dinner" not in sources.read(b, f"swim:mail/{b}/{ck}")["text"]
    assert "Dinner" in sources.read("zero", f"swim:mail/zero/{ck}")["text"]
    from swim.server import app
    got = TestClient(app).get(f"/api/ws/{b}/mail/{ck}").json()
    assert [m["body"] for m in got["messages"]] == ["Are you free for the cinoche shoot?", "Yes, the shoot works for me"]
    assert got["placed"]["chat"] and got["placed"]["to"] == [a]  # the latest exchange is Alpha's
    # unread: a project's row is unread by its own span only
    assert rows(a)[ck]["unread"]  # "And the budget?", the last one, is unread
    mail._mark([m for m in mail._box(b)["messages"].values()], read=False)  # everything unread
    mail.conversation(a, ck)  # Alpha opens it: its span is read, nothing else
    now = lambda w: {r["key"]: r for r in mail.inbox(w)}[ck]["unread"]  # no fetch: the service would say read again
    assert not now(a) and now(b) and now("zero")


def test_a_reply_from_a_project_goes_to_the_real_conversation(two, monkeypatch):
    a, b, acc = two["a"], two["b"], two["acc"]
    fake(monkeypatch, a, b)
    push(msg("1", "The cinoche shoot is moved", 5))
    routing.place(acc)
    mail.sync(b)
    mail.send(b, mail.key(acc, CID), "reply", [], [], "Noted")
    assert sessions.plan()["profiles"]["zero"]["send"]["linkedin"][0]["conversation"] == CID


def test_the_owners_word_wins(two, monkeypatch):
    a, b, acc = two["a"], two["b"], two["acc"]
    fake(monkeypatch, a, b, also={"Great": [b]})  # a short reply goes with the exchange it answers
    ck = mail.key(acc, CID)
    push(msg("1", "Hello", 10), msg("2", "The cinoche shoot is on", 2), msg("3", "Great", 1, me=True))
    routing.place(acc)
    assert texts(b, ck) == ["The cinoche shoot is on", "Great"]
    got = routing.fix(acc, CID, [a])  # Fix: the latest exchange is Alpha's
    assert got["by"] == "you" and got["to"] == [a] and got["messages"] == 2
    assert texts(a, ck) == ["The cinoche shoot is on", "Great"] and ck not in rows(b)
    assert rows(a)[ck]["why"] == "placed:you"
    fake(monkeypatch, a, b, also={"The cinoche shoot is on": [b]})
    push(msg("4", "See you", 0.5))
    routing.place(acc)
    assert ck not in rows(b)  # the step never changes what the owner said
    with pytest.raises(ValueError):
        routing.fix(acc, CID, ["zero"])


def test_no_step_when_no_project_reads_the_account(home, monkeypatch):
    sessions.report("zero", "linkedin", True)
    sessions.switch("zero", "linkedin", True)
    asked = []
    monkeypatch.setattr(chats, "propose", lambda *a: asked.append(a) or [])
    push(msg("1", "About the cinoche shoot", 1))
    assert routing.place(sessions.account("zero", "linkedin")) == 0 and asked == []
    mail.sync("zero")
    assert rows("zero")  # Zero sees it all


def test_filters_and_contacts_do_not_place_a_chat(two, monkeypatch):
    """No deterministic rule: a filter of Alpha's or Guillaume linked to Alpha alone hands it nothing; only the step."""
    a, b, acc = two["a"], two["b"], two["acc"]
    g = people.everyone()[0]
    people.update(g["id"], {"workspaces": [a]})
    records.create(a, "filter", {"title": "Cinoche", "match": "all", "conditions": [{"field": "body", "op": "contains", "value": "cinoche"}]}, by="you")
    push(msg("1", "Cinoche: dinner after the premiere?", 1))
    mail.sync(a)
    assert not rows(a)
    monkeypatch.setattr(chats, "propose", lambda *x: [{"message": "c1.m1", "workspaces": [], "why": "dinner"}])
    assert routing.place(acc) == 1 and not rows(a) and rows("zero")


def test_old_messages_stay_in_zero_unread_by_the_step(two, monkeypatch):
    a, b, acc = two["a"], two["b"], two["acc"]
    asked = fake(monkeypatch, a, b)
    push(*[msg(str(i), f"cinoche note {i}", 100 - i) for i in range(chats.NEW + 5)])
    assert routing.place(acc) == chats.NEW
    assert asked[0].count(" NEW: ") == chats.NEW
    assert rows(b)[mail.key(acc, CID)]["count"] == chats.NEW
    assert routing.place(acc) == 0  # the older ones are not asked about again
