"""Sent and Drafts (mailfolders.py): asked of the mailbox only when the view is opened, a page at a time, kept a
moment, dropped when a draft is saved from Swim; a conversation Swim holds none of still opens; a new email's draft
is written again or sent; Discard deletes it. Composio is faked."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import composio, mail, mailboxes, mailfolders, people, permissions, settings, store
from test_swim import H, home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)


def gm(mid, sender, to, subject, hours, thread, labels):
    return {"messageId": mid, "threadId": thread, "sender": sender, "to": to, "subject": subject, "messageText": "",
            "preview": {"body": f"text of {mid}"}, "labelIds": list(labels), "messageTimestamp": (NOW - timedelta(hours=hours)).isoformat()}


INBOX = [gm("1", "Ada <ada@client.com>", "Me <me@work.com>", "Contract", 5, "tada", ["INBOX"])]
SENT = [gm("s3", "Me <me@work.com>", "Ada <ada@client.com>", "Re: Contract", 1, "tada", ["SENT"]),
        gm("s2", "Me <me@work.com>", "Zoe <zoe@far.org>", "Hello", 2, "tzoe", ["SENT"]),
        gm("s1", "Me <me@work.com>", "Ada <ada@client.com>", "Contract", 6, "tada", ["SENT"])]
DRAFTS = [gm("d1", "Me <me@work.com>", "Kim <kim@x.org>", "Plan", 0.5, "tkim", ["DRAFT"])]


@pytest.fixture
def box(home, monkeypatch):
    calls = []

    def call(method, path, body=None, query=None):
        slug, args = path.rsplit("/", 1)[-1], (body or {}).get("arguments", {})
        calls.append((slug, args))
        if slug == "GMAIL_FETCH_EMAILS":
            q = args["query"]
            if q == "in:sent":  # a page of two, then the rest
                return {"successful": True, "data": {"messages": SENT[2:] if args.get("page_token") else SENT[:2],
                                                     **({} if args.get("page_token") else {"nextPageToken": "p2"})}}
            if q == "in:drafts":
                return {"successful": True, "data": {"messages": DRAFTS}}
            if q.startswith(("is:unread", "in:sent")):
                return {"successful": True, "data": {"messages": []}}
            return {"successful": True, "data": {"messages": INBOX}}
        if slug == "GMAIL_FETCH_MESSAGE_BY_THREAD_ID":
            return {"successful": True, "data": {"messages": [m for m in INBOX + SENT if m["threadId"] == args["thread_id"]]}}
        if slug == "GMAIL_LIST_LABELS":
            return {"successful": True, "data": {"labels": []}}
        raise AssertionError(path)
    monkeypatch.setattr(composio, "_call", call)
    monkeypatch.setattr(mail, "_later", lambda work: work())
    settings.set_key("COMPOSIO_API_KEY", "ak_test")
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"}]})
    store.update_workspace("zero", {"accounts": ["ca_work"]})
    people.create({"name": "Ada", "emails": ["ada@client.com"]})
    mailfolders.forget()
    mailfolders._WHERE.clear()
    return calls


def listed(calls, q):
    return [a for s, a in calls if s == "GMAIL_FETCH_EMAILS" and a["query"] == q]


def test_sent_is_asked_when_opened_a_page_at_a_time_and_kept(box):
    mail.sync("zero")
    assert not listed(box, "in:sent") and not listed(box, "in:drafts")  # the routine's fetch asks neither
    got = mailfolders.listing("zero", "sent", 1)
    assert [r["subject"] for r in got["rows"]] == ["Re: Contract"] and got["rows"][0]["to"] == ["Ada"] and got["more"]
    assert len(listed(box, "in:sent")) == 1 and listed(box, "in:sent")[0]["include_payload"] is False
    mailfolders.listing("zero", "sent", 1)
    assert len(listed(box, "in:sent")) == 1  # kept: no second call
    got = mailfolders.listing("zero", "sent", 5)
    assert [r["subject"] for r in got["rows"]] == ["Re: Contract", "Hello"] and not got["more"]  # Ada's conversation once
    assert listed(box, "in:sent")[-1]["page_token"] == "p2"
    assert got["rows"][0]["held"] and not got["rows"][1]["held"]
    mailfolders.forget()
    mailfolders.listing("zero", "sent", 1)
    assert len(listed(box, "in:sent")) == 3


def test_a_conversation_swim_holds_none_of_opens_from_sent(box):
    mail.sync("zero")
    rows = mailfolders.listing("zero", "sent", 5)["rows"]
    ck = next(r["key"] for r in rows if r["subject"] == "Hello")
    c = mail.conversation("zero", ck, whole=True)
    assert [m["subject"] for m in c["messages"]] == ["Hello"] and c["messages"][0]["me"]
    n = sum(1 for s, _ in box if s == "GMAIL_FETCH_MESSAGE_BY_THREAD_ID")
    mail.conversation("zero", ck, whole=True)
    assert sum(1 for s, _ in box if s == "GMAIL_FETCH_MESSAGE_BY_THREAD_ID") == n  # kept
    with pytest.raises(KeyError):
        mail.conversation("zero", "never-listed")


def test_a_shared_account_shows_a_held_conversation_only_where_it_goes(box, tmp_path):
    wid = store.add_workspace(tmp_path / "acme", "Acme")["id"]
    store.update_workspace(wid, {"accounts": ["ca_work"]})
    mail.sync("zero"), mail.sync(wid)
    people.update(people.find("Ada")["people"][0]["id"], {"link": wid})  # Ada's conversation is Acme's
    mailfolders.forget()
    assert {r["subject"] for r in mailfolders.listing(wid, "sent", 5)["rows"]} == {"Re: Contract", "Hello"}
    assert {r["subject"] for r in mailfolders.listing("zero", "sent", 5)["rows"]} == {"Hello"}  # none answered: where it is read


def test_drafts_open_edit_send_and_discard(box, monkeypatch):
    from swim import server
    mail.sync("zero")
    rows = mailfolders.listing("zero", "drafts", 5)["rows"]
    assert rows[0]["mid"] == "d1" and rows[0]["to"] == ["Kim"]
    went = []
    whole = {"id": "r1", "message": {"id": "d1", "threadId": "tkim", "labelIds": ["DRAFT"], "internalDate": "1700000000000",
                                     "payload": {"mimeType": "text/plain", "headers": [{"name": "To", "value": "Kim <kim@x.org>"},
                                                 {"name": "Subject", "value": "Plan"}], "body": {"data": "VGhlIHBsYW4="}}}}
    monkeypatch.setattr(mailboxes, "_get", lambda acc, url: {"drafts": [{"id": "r1", "message": {"id": "d1"}}]} if url.endswith("drafts?maxResults=500")
                        else whole if "/drafts/r1" in url else {})
    monkeypatch.setattr(mailboxes, "_proxy", lambda acc, method, url, raw, kind: went.append((method, url, raw)) or {"id": "r1"})
    monkeypatch.setattr(mailboxes, "_json", lambda acc, method, url, body=None: went.append((method, url, body)) or {})
    with TestClient(server.app) as client:
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        d = client.get("/api/ws/zero/mailfolders/drafts/open", params={"account": "ca_work", "mid": "d1"}, headers=H).json()
        assert d["reply"] is False and d["did"] == "r1" and d["to"] == "kim@x.org" and d["body"] == "The plan"
        body = {"account": "ca_work", "did": "r1", "do": "draft", "to": "kim@x.org", "subject": "Plan", "body": "The plan, v2"}
        assert client.post("/api/ws/zero/mailfolders/drafts/save", json=body, headers=agent).status_code == 403
        assert client.post("/api/ws/zero/mailfolders/drafts/save", json=body, headers=H).json()["draft"] == "r1"
        method, url, raw = went[-1]
        assert method == "PUT" and url.endswith("/drafts/r1?uploadType=multipart") and b"The plan, v2" in raw
        assert not mailfolders._KEPT  # dropped: the next opening asks again
        client.post("/api/ws/zero/mailfolders/drafts/save", json={**body, "do": "send"}, headers=H)
        assert went[-1] == ("POST", f"{mailboxes.GMAIL}/drafts/send", {"id": "r1"})
        r = {"account": "ca_work", "mid": "d1"}
        assert client.post("/api/ws/zero/mailfolders/drafts/discard", json=r, headers=agent).status_code == 403
        assert client.post("/api/ws/zero/mailfolders/drafts/discard", json=r, headers=H).json() == {"dropped": True}
        assert went[-1] == ("DELETE", f"{mailboxes.GMAIL}/drafts/r1", None)
        assert client.post("/api/ws/zero/mailfolders/drafts/discard", json={**r, "account": "ca_other"}, headers=H).status_code == 400
        assert client.get("/api/ws/zero/mailfolders/junk", headers=H).status_code == 404


def test_a_reply_draft_opens_in_its_conversation(box, monkeypatch):
    mail.sync("zero")
    whole = {"id": "r2", "message": {"id": "d2", "threadId": "tada", "labelIds": ["DRAFT"], "payload": {"headers": [
        {"name": "In-Reply-To", "value": "<x@y>"}]}}}
    monkeypatch.setattr(mailboxes, "_get", lambda acc, url: {"drafts": [{"id": "r2", "message": {"id": "d2"}}]} if "maxResults" in url else whole)
    got = mailfolders.open_draft("zero", "ca_work", "d2")
    assert got == {"reply": True, "key": mail.key("ca_work", "tada")}
