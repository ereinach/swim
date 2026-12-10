"""Cards of a reply (cards.py): an event, a person, a comparison, a text revised; and a reply on LinkedIn (compose.py)."""
from fastapi.testclient import TestClient

from swim import agent, cards, compose, mail, people, permissions, records, store
from test_swim import H, home  # noqa: F401  (the fixture)

REPLY = """Here.

```event
title: Démo avec la MRC
start: 2026-11-25T10:00
end: 2026-11-25T11:00
where: Zoom
guests: Eve-Marie, François

Bring the pricing grid.
```

```person
name: Eve-Marie Préfontaine
company: MRC de la Haute-Yamaska
emails: eve@example.com
```

```compare Which plan
| Plan | Price | Pages |
|---|---|---|
| Blocks of 25 (recommended) | 250 | 25 |
| Unlimited | 900 | ∞ |
```

```revise Clause 4
The client pays
<<<
in 60 days.
===
in 30 days.
>>>
Signed.
```"""


def test_cards_are_read_out_of_the_reply():
    body, extra = cards.parse(REPLY)
    assert body == "Here."
    e = extra["events"][0]
    assert e["title"] == "Démo avec la MRC" and e["start"] == "2026-11-25T10:00" and e["where"] == "Zoom" and e["note"] == "Bring the pricing grid."
    assert extra["contacts"][0]["company"] == "MRC de la Haute-Yamaska"
    c = extra["compare"]
    assert c["title"] == "Which plan" and c["head"] == ["Plan", "Price", "Pages"]
    assert c["rows"][0] == {"cells": ["Blocks of 25", "250", "25"], "recommended": True} and not c["rows"][1]["recommended"]
    assert extra["revise"] == {"title": "Clause 4", "parts": [{"same": "The client pays"}, {"before": "in 60 days.", "after": "in 30 days."}, {"same": "Signed."}]}
    assert cards.parse("Nothing.") == ("Nothing.", {})


def test_the_owner_adds_the_event_and_the_person(home):  # noqa: F811
    from swim.server import app
    t = agent._finish("zero", store.create_thread("zero", "Meet")["id"], REPLY)
    m = next(x for x in t["messages"] if x.get("events"))
    assert m["contacts"][0]["known"] == [] and m["compare"] and m["revise"] and t["needs_you"]
    with TestClient(app) as c:
        at = f"/api/ws/zero/threads/{t['id']}/cards"
        assert c.post(at, json={"message": m["id"], "kind": "event"}, headers={**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}).status_code == 403
        r = c.post(at, json={"message": m["id"], "kind": "event", "fields": {"start": "2026-11-26T09:30", "end": "2026-11-26T10:30", "alert": "10"}}, headers=H)
        assert r.status_code == 200, r.text
        ev = next(x for x in r.json()["messages"] if x["id"] == m["id"])["events"][0]
        f = records.get("zero", "event", ev["id"])["fields"]
        assert f["start"] == "2026-11-26T09:30" and f["owner"] == "you" and "Where: Zoom" in f["note"] and f["alert"] == 10
        assert c.post(at, json={"message": m["id"], "kind": "event"}, headers=H).status_code == 400  # done already
        r = c.post(at, json={"message": m["id"], "kind": "person"}, headers=H)
        pid = next(x for x in r.json()["messages"] if x["id"] == m["id"])["contacts"][0]["id"]
        assert people.get(pid)["company"] == "MRC de la Haute-Yamaska"
    again = cards.known([{"name": "Eve-Marie Préfontaine", "emails": "eve@example.com"}])
    assert again[0]["known"][0]["id"] == pid  # the next card says People has her


def test_a_reply_on_linkedin_goes_to_its_conversation(home, monkeypatch):  # noqa: F811
    went = []
    monkeypatch.setattr(mail, "_box", lambda wid: {"messages": {"1": {"account": "web:linkedin:zero", "thread": "c1", "id": "1", "app": "linkedin",
                                                                       "date": "2026-11-19", "me": False, "from": {"name": "Ana"}}}})
    monkeypatch.setattr(mail, "draft", lambda wid, ck, text: went.append(("draft", ck, text)))
    monkeypatch.setattr(mail, "send", lambda wid, ck, do, to, cc, text: went.append((do, ck, text)))
    ck = mail.key("web:linkedin:zero", "c1")
    body, emails = compose.parse_email(f"```message\nreply: {ck}\n\nMerci Ana !\n```")
    e = compose.channel("zero", emails)[0]
    assert e["channel"] == "linkedin" and e["with"] == "Ana"
    t = store.create_thread("zero", "Answer Ana")
    t = agent._finish("zero", t["id"], f"```message\nreply: {ck}\n\nMerci Ana !\n```")
    m = next(x for x in t["messages"] if x.get("emails"))
    compose.go("zero", t["id"], m["id"], 0, "draft", {"body": "Merci Ana, à bientôt !"})
    compose.go("zero", t["id"], m["id"], 0, "send", {})
    assert went == [("draft", ck, "Merci Ana, à bientôt !"), ("reply", ck, "Merci Ana, à bientôt !")]


def test_an_event_goes_to_google_calendar_when_the_workspace_has_it(home, monkeypatch):  # noqa: F811
    from swim import mailboxes
    sent = []
    monkeypatch.setattr(cards, "calendar", lambda wid: "ca_cal")
    monkeypatch.setattr(mailboxes, "_run", lambda slug, acc, args: sent.append((slug, acc, args)) or {"response_data": {"id": "g1", "htmlLink": "https://cal/g1"}})
    t = agent._finish("zero", store.create_thread("zero", "Meet")["id"], REPLY)
    m = next(x for x in t["messages"] if x.get("events"))
    assert m["events"][0]["google"]
    t = cards.apply("zero", t["id"], m["id"], "event", 0, "add", {"guests": "Eve <eve@example.com>, François"})
    slug, acc, a = sent[0]
    assert slug == "GOOGLECALENDAR_CREATE_EVENT" and acc == "ca_cal" and a["summary"] == "Démo avec la MRC" and a["location"] == "Zoom"
    assert a["start_datetime"].startswith("2026-11-25T10:00:00") and a["end_datetime"].startswith("2026-11-25T11:00:00")
    assert a["attendees"] == ["eve@example.com"] and a["send_updates"] == "none" and "François" in a["description"]
    e = next(x for x in t["messages"] if x["id"] == m["id"])["events"][0]
    assert e["done"] == "google" and e["link"] == "https://cal/g1"
    assert not records.find("zero", "event")  # not on Swim's calendar
    assert cards.google("ca", {"title": "Off", "start": "2026-12-24"}) and sent[-1][2]["start_date"] == "2026-12-24" and sent[-1][2]["end_date"] == "2026-12-25"
