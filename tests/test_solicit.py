"""The solicitation policy (solicit.py). Composio, the model and the unsubscribe POST are faked: nothing reaches a
real mailbox."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import composio, directory, mail, mailboxes, people, permissions, records, settings, solicit, store
from test_swim import H, home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)
ONE = "https://news.example.com/u/1"


def gm(mid, sender, subject, hours=1, thread=None, one_click=False, unsub=""):
    heads = [{"name": "From", "value": sender}]
    if unsub:
        heads.append({"name": "List-Unsubscribe", "value": unsub})
    if one_click:
        heads.append({"name": "List-Unsubscribe-Post", "value": "List-Unsubscribe=One-Click"})
    return {"messageId": mid, "threadId": thread or f"t{mid}", "sender": sender, "to": "Me <me@work.com>",
            "subject": subject, "messageText": "Hello", "labelIds": ["INBOX"], "payload": {"headers": heads},
            "messageTimestamp": (NOW - timedelta(hours=hours)).isoformat()}


MAIL = []
CONTACTS = {"ok": True, "book": set()}


@pytest.fixture
def box(home, monkeypatch):
    """A Gmail account ticked in Zero, Composio answering with MAIL, the step and the POST faked."""
    calls, posts = [], []
    MAIL[:] = []
    CONTACTS.update(ok=True, book=set())

    def call(method, path, body=None, query=None):
        calls.append((path.rsplit("/", 1)[-1], (body or {}).get("arguments", {})))
        slug, args = calls[-1]
        if slug == "GMAIL_FETCH_EMAILS":
            if args["query"].startswith("in:sent"):
                return {"successful": True, "data": {"messages": [{"messageId": "s1", "threadId": "tmine"}]}}
            if args["query"].startswith("is:unread"):
                return {"successful": True, "data": {"messages": []}}
            return {"successful": True, "data": {"messages": MAIL}}
        if slug == "GMAIL_LIST_LABELS":
            return {"successful": True, "data": {"labels": []}}
        if slug == "GMAIL_SEARCH_PEOPLE":
            if not CONTACTS["ok"]:
                return {"successful": False, "error": "insufficient scopes"}
            hit = args["query"] in CONTACTS["book"]
            return {"successful": True, "data": {"results": [{"person": {"emailAddresses": [{"value": args["query"]}]}}] if hit else []}}
        if slug == "GMAIL_ADD_LABEL_TO_EMAIL":
            return {"successful": True, "data": {}}
        raise AssertionError(path)
    monkeypatch.setattr(composio, "_call", call)
    monkeypatch.setattr(solicit, "_post", lambda url: posts.append(url) or 200)
    monkeypatch.setattr(solicit, "_public", lambda host: True)
    monkeypatch.setattr(solicit, "soon", lambda acc, app: False)  # passes run by the test itself
    settings.set_key("COMPOSIO_API_KEY", "ak_test")
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"}]})
    store.update_workspace("zero", {"accounts": ["ca_work"]})
    people.create({"name": "Ada", "emails": ["ada@client.com"]})
    return {"calls": calls, "posts": posts}


VERDICTS = {}


@pytest.fixture
def step(monkeypatch):
    asked = []

    def judge(acc, by, lines_):
        asked.append(sorted(by))
        return {a: {"kind": "unsure", "confidence": 0.0, "line": "", "why": "?"} | VERDICTS.get(a, {}) for a in by}
    VERDICTS.clear()
    monkeypatch.setattr(solicit, "judge", judge)
    return asked


def turn_on(days_ago=0):
    solicit.turn("ca_work", True, NOW - timedelta(days=days_ago, hours=10))


def fetch_and_run(now=None):
    mail.fetch("ca_work", "gmail", NOW)
    return solicit.run("ca_work", "gmail", now or NOW)


def did(do=None):
    return [e for e in solicit.state()["log"] if do is None or e["do"] == do]


def spammed(calls):
    return [a["message_id"] for s, a in calls if s == "GMAIL_ADD_LABEL_TO_EMAIL" and "SPAM" in a["add_label_ids"]]


def test_headers_are_kept():
    m = mailboxes.Gmail.read("a", gm("1", "N <n@x.com>", "Hi", one_click=True, unsub=f"<mailto:u@x.com>, <{ONE}>"))
    assert m["one_click"] and solicit.one_click(m) == ONE
    assert not solicit.one_click({**m, "one_click": False})
    assert not solicit.one_click({**m, "unsubscribe": "<http://news.example.com/u>"})


def test_off_until_turned_on(box, step):
    MAIL[:] = [gm("1", "Pitch <sales@agency.io>", "Grow your leads")]
    assert fetch_and_run() == 0 and not step


def test_only_strangers_and_only_mail_after_it_was_turned_on(box, step):
    store.write_json(directory._file("ca_work"), {"seen": "", "people": {"old@friend.com": {"name": "", "conversations": {}}}})
    MAIL[:] = [gm("1", "Ada <ada@client.com>", "Contract"),  # in People
               gm("2", "Old <old@friend.com>", "Hi"),  # the owner wrote to them
               gm("3", "Bob <bob@x.org>", "Re: lunch", thread="tmine"),  # the owner wrote in that conversation
               gm("4", "Pitch <sales@agency.io>", "Grow your leads"),  # a stranger
               gm("5", "Early <early@agency.io>", "Before", hours=30)]  # before it was turned on
    turn_on()
    assert fetch_and_run() == 1 and step == [["sales@agency.io"]]
    assert fetch_and_run() == 0 and len(step) == 1  # the playhead moved, and each sender is asked once


def test_transactional_and_leads_are_never_touched(box, step):
    VERDICTS.update({"no-reply@shop.com": {"kind": "transactional", "confidence": 1.0},
                     "buyer@corp.com": {"kind": "lead", "confidence": 1.0}})
    MAIL[:] = [gm("1", "Shop <no-reply@shop.com>", "Your receipt"), gm("2", "Buyer <buyer@corp.com>", "Your offer")]
    turn_on()
    fetch_and_run()
    assert not did() and not spammed(box["calls"]) and not box["posts"]


def test_not_sure_is_asked_never_acted_on(box, step):
    VERDICTS["maybe@agency.io"] = {"kind": "cold", "confidence": 0.7}
    MAIL[:] = [gm("1", "Maybe <maybe@agency.io>", "Quick question")]
    turn_on()
    fetch_and_run()
    assert list(solicit.state()["asked"]) == ["maybe@agency.io"] and not spammed(box["calls"])
    assert solicit.answer("maybe@agency.io", False) == {"kept": True}
    assert "maybe@agency.io" in solicit.state()["keep"] and not spammed(box["calls"])


def test_said_a_solicitation_is_acted_on(box, step):
    MAIL[:] = [gm("1", "Maybe <maybe@agency.io>", "Quick question")]
    turn_on()
    fetch_and_run()
    assert solicit.answer("maybe@agency.io", True) == {"kind": "cold"}
    assert spammed(box["calls"]) == ["1"] and did("spam")


def test_cold_is_spam_only_when_the_contacts_say_it_is_a_stranger(box, step):
    VERDICTS.update({a: {"kind": "cold", "confidence": 0.95} for a in ("a@agency.io", "b@agency.io")})
    MAIL[:] = [gm("1", "A <a@agency.io>", "Leads"), gm("2", "B <b@agency.io>", "SEO")]
    CONTACTS["book"] = {"b@agency.io"}
    turn_on()
    fetch_and_run()
    assert spammed(box["calls"]) == ["1"]
    held = mail._account("ca_work")["messages"]
    assert "SPAM" in next(m for m in held.values() if m["id"] == "1")["labels"]
    assert "b@agency.io" in solicit.state()["keep"]  # in Google's contacts: left alone for good
    assert not box["posts"]  # never unsubscribed from cold mail


def test_contacts_unreadable_lists_instead(box, step):
    VERDICTS["a@agency.io"] = {"kind": "cold", "confidence": 1.0}
    MAIL[:] = [gm("1", "A <a@agency.io>", "Leads")]
    CONTACTS["ok"] = False
    turn_on()
    fetch_and_run()
    assert not spammed(box["calls"]) and did("would_spam")


def test_newsletter_trial_then_one_click(box, step):
    VERDICTS.update({"news@letter.com": {"kind": "newsletter", "confidence": 1.0},
                     "plain@letter.com": {"kind": "newsletter", "confidence": 1.0}})
    MAIL[:] = [gm("1", "News <news@letter.com>", "Weekly", one_click=True, unsub=f"<{ONE}>"),
               gm("2", "Plain <plain@letter.com>", "Weekly", unsub="<mailto:out@letter.com>")]
    turn_on()
    fetch_and_run()
    assert not box["posts"] and {e["do"] for e in did()} == {"would_unsubscribe", "cannot_unsubscribe"}
    fetch_and_run(NOW + timedelta(days=solicit.TRIAL + 1))  # the trial is over: what was listed goes, once
    fetch_and_run(NOW + timedelta(days=solicit.TRIAL + 2))
    assert box["posts"] == [ONE] and len(did("unsubscribed")) == 1


def test_kept_during_the_trial_is_never_unsubscribed(box, step):
    VERDICTS["news@letter.com"] = {"kind": "newsletter", "confidence": 1.0}
    MAIL[:] = [gm("1", "News <news@letter.com>", "Weekly", one_click=True, unsub=f"<{ONE}>")]
    turn_on()
    fetch_and_run()
    solicit.keep(did("would_unsubscribe")[0]["id"])
    fetch_and_run(NOW + timedelta(days=solicit.TRIAL + 1))
    assert not box["posts"]


def test_a_line_lets_the_sender_in_until_it_ends(box, step, tmp_path):
    wid = store.add_workspace(tmp_path / "run", "Running")["id"]
    store.update_workspace(wid, {"accounts": ["ca_work"]})
    line = solicit.set_lines(wid, [{"text": "new running shoes", "until": (NOW + timedelta(days=3)).date().isoformat()}])[0]
    VERDICTS["shop@shoes.com"] = {"kind": "cold", "confidence": 1.0, "line": line["id"]}
    MAIL[:] = [gm("1", "Shoes <shop@shoes.com>", "Our new trail shoes")]
    turn_on()
    fetch_and_run()
    f = records.find(wid, "filter")
    assert len(f) == 1 and f[0]["fields"]["on"] and not spammed(box["calls"]) and did("shown")
    solicit.set_lines(wid, [{**line, "until": (NOW - timedelta(days=1)).date().isoformat()}])  # it ended
    MAIL.append(gm("2", "Shoes <shop@shoes.com>", "Last chance", hours=0.5))
    fetch_and_run()
    assert not records.find(wid, "filter")[0]["fields"]["on"] and spammed(box["calls"]) == ["2"]


def test_a_line_ends_with_its_task(home):
    wid = "zero"
    t = records.create(wid, "task", {"title": "Buy a gift"})
    line = solicit.set_lines(wid, [{"text": "a gift for a friend", "task": t["id"]}])[0]
    assert solicit.alive(wid, line)
    records.update(wid, "task", t["id"], {"status": "done"})
    assert not solicit.alive(wid, line)
    with pytest.raises(ValueError):
        solicit.set_lines(wid, [{"text": "x", "until": "soon"}])


def test_unsubscribe_refuses_what_is_not_a_public_https_address(monkeypatch):
    monkeypatch.setattr(solicit, "_post", lambda url: pytest.fail("posted"))
    assert solicit.unsubscribe("http://example.com/u") == "not an https address"
    assert solicit.unsubscribe("https://127.0.0.1:4747/api/restart") == "not a public address"
    assert solicit.unsubscribe("https://localhost/u") == "not a public address"


def test_routes_are_the_owners(box, step):
    VERDICTS["a@agency.io"] = {"kind": "cold", "confidence": 1.0}
    MAIL[:] = [gm("1", "A <a@agency.io>", "Leads", hours=-1)]  # after the policy is turned on, below
    from swim.server import app
    with TestClient(app) as c:
        t = store.create_thread("zero", "Mail")
        badge = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        assert c.post("/api/ws/zero/solicit/accounts", json={"account": "ca_work", "on": True}, headers=badge).status_code == 403
        assert c.post("/api/ws/zero/solicit/accounts", json={"account": "ca_work", "on": True}, headers=H).status_code == 200
        assert c.put("/api/ws/zero/solicit/lines", json={"lines": [{"text": "socks"}]}, headers=badge).status_code == 403
        assert c.put("/api/ws/zero/solicit/lines", json={"lines": [{"text": "socks"}]}, headers=H).json()["lines"][0]["text"] == "socks"
        fetch_and_run(datetime.now().astimezone() + timedelta(hours=1))
        e = did("spam")[0]
        assert c.post(f"/api/ws/zero/solicit/log/{e['id']}", json={"do": "undo"}, headers=badge).status_code == 403
        assert c.get("/api/ws/zero/solicit", headers=badge).json()["lines"][0]["text"] == "socks"  # reading is open
        assert c.post(f"/api/ws/zero/solicit/log/{e['id']}", json={"do": "undo"}, headers=H).status_code == 200
    assert [a for s, a in box["calls"] if s == "GMAIL_ADD_LABEL_TO_EMAIL" and "INBOX" in a["add_label_ids"]]
    assert "a@agency.io" in solicit.state()["keep"]
    assert "SPAM" not in next(m for m in mail._account("ca_work")["messages"].values() if m["id"] == "1")["labels"]
