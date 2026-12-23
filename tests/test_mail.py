"""Mail: mailboxes in the Inbox, opt-in only, and filtering out in Zero. Composio and the model are faked."""
import os
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import composio, mail, mailboxes, people, permissions, records, settings, store
from test_swim import H, home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)


def gm(mid, sender, subject, hours=1, thread=None, body="Hello", labels=("INBOX",)):
    return {"messageId": mid, "threadId": thread or f"t{mid}", "sender": sender, "to": "Me <me@work.com>",
            "subject": subject, "messageText": body, "labelIds": list(labels),
            "messageTimestamp": (NOW - timedelta(hours=hours)).isoformat(), "attachmentList": [{"filename": "a.pdf", "mimeType": "application/pdf"}]}


MAIL = [
    gm("1", "Ada <ada@client.com>", "Contract"),  # a contact
    gm("2", "Bob <bob@x.org>", "Re: our call", thread="tsent"),  # in a conversation the owner wrote in
    gm("3", "Bank <alerts@bank.com>", "Your statement"),  # stays out
    gm("4", "Shop <deals@shop.com>", "50% off"),  # stays out: noise
    gm("5", "Bank <alerts@bank.com>", "Card used", hours=100),  # older than 48 hours
]


def b64(text):
    import base64
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


# What Gmail gives beyond the fetch: the owner's reply in "our call", and the HTML of its first message.
WHOLE = [{**gm("s1", "Me <me@work.com>", "Re: our call", hours=0.5, thread="tsent", body="Sure"),
          "attachmentList": [{"filename": "a.pdf", "mimeType": "application/pdf"}, {"filename": "logo.png", "mimeType": "image/png"}], "payload": {
    "mimeType": "multipart/related", "parts": [
        {"mimeType": "multipart/alternative", "parts": [
            {"mimeType": "text/plain", "body": {"data": b64("Sure, see you")}},
            {"mimeType": "text/html", "headers": [{"name": "Content-Type", "value": 'text/html; charset="UTF-8"'}],
             "body": {"data": b64('<p>Sure, <a href="https://x.org">see you</a> <img src="cid:logo@x"></p>')}}]},
        {"mimeType": "image/png", "filename": "logo.png", "headers": [{"name": "Content-ID", "value": "<logo@x>"}],
         "body": {"attachmentId": "att1"}},
        {"mimeType": "application/pdf", "filename": "a.pdf", "body": {"attachmentId": "att2", "size": 2}}]}}]


@pytest.fixture
def box(home, monkeypatch):
    """A Gmail account ticked in Zero, and Composio answering with MAIL."""
    calls = []

    def call(method, path, body=None, query=None):
        calls.append((path, body))
        slug, args = path.rsplit("/", 1)[-1], (body or {}).get("arguments", {})
        if slug == "GMAIL_FETCH_EMAILS":
            if args["query"].startswith("is:unread"):
                return {"successful": True, "data": {"messages": [{"messageId": m["messageId"], "threadId": m["threadId"]}
                                                                  for m in MAIL if "UNREAD" in m["labelIds"]]}}
            if args["query"].startswith("in:sent"):
                return {"successful": True, "data": {"messages": [{"messageId": "s1", "threadId": "tsent"}]}}
            return {"successful": True, "data": {"messages": MAIL}}
        if slug == "GMAIL_FETCH_MESSAGE_BY_THREAD_ID":
            return {"successful": True, "data": {"messages": [m for m in MAIL + WHOLE if m["threadId"] == args["thread_id"]]}}
        if slug == "GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID":
            return {"successful": True, "data": next(m for m in MAIL + WHOLE if m["messageId"] == args["message_id"])}
        if slug == "GMAIL_LIST_LABELS":
            return {"successful": True, "data": {"labels": [{"id": "INBOX", "name": "INBOX", "type": "system"},
                                                            {"id": "Label_6", "name": "Clients", "type": "user"}]}}
        if slug == "GMAIL_GET_ATTACHMENT":
            return {"successful": True, "data": {"file": {"s3url": "data:image/png;base64,aGk=", "mimetype": "image/png"}}}
        if slug in ("GMAIL_ADD_LABEL_TO_EMAIL", "GMAIL_MODIFY_THREAD_LABELS", "GMAIL_REPLY_TO_THREAD", "GMAIL_FORWARD_MESSAGE"):
            return {"successful": True, "data": {}}
        raise AssertionError(path)
    monkeypatch.setattr(composio, "_call", call)
    monkeypatch.setattr(mail, "_later", lambda work: work())  # marking read on the service, at once in the tests
    settings.set_key("COMPOSIO_API_KEY", "ak_test")
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"}]})
    store.update_workspace("zero", {"accounts": ["ca_work"]})
    people.create({"name": "Ada", "emails": ["ada@client.com"]})
    return calls


@pytest.fixture
def acme(box, tmp_path):
    """The same mailbox in Acme alone, Ada and Bob linked to it: there, mail shows only when something lets it in."""
    wid = store.add_workspace(tmp_path / "acme", "Acme")["id"]
    store.update_workspace(wid, {"accounts": ["ca_work"]})
    store.update_workspace("zero", {"accounts": []})
    people.update(people.find("Ada")["people"][0]["id"], {"link": wid})
    people.update(people.create({"name": "Bob", "emails": ["bob@x.org"]})["id"], {"link": wid})
    return wid


def test_zero_shows_all_but_what_it_filters_out(box):
    assert mail.sync("zero") == 5
    shown = {r["subject"]: r["why"] for r in mail.inbox("zero")}
    assert shown == {"Contract": "contact", "Re: our call": "reply", "Your statement": "rest", "50% off": "rest", "Card used": "rest"}
    records.create("zero", "filter", {"title": "Bank", "conditions": [{"field": "domain", "value": "bank.com"}]})  # an IN filter: moot here
    records.create("zero", "filter", {"title": "Shop", "conditions": [{"field": "domain", "value": "shop.com"}], "out": True})
    assert {r["subject"] for r in mail.inbox("zero")} == {"Contract", "Re: our call", "Your statement", "Card used"}
    m = mail.conversation("zero", next(r["key"] for r in mail.inbox("zero") if r["subject"] == "Contract"))["messages"][0]
    assert m["from"] == {"name": "Ada", "address": "ada@client.com"} and m["attachments"][0]["name"] == "a.pdf"
    assert m["url"] == "https://mail.google.com/mail/?authuser=me@work.com#all/t1" and m["read"] is True


def test_zero_does_not_show_what_another_workspace_takes(box, tmp_path):
    wid = store.add_workspace(tmp_path / "acme", "Acme")["id"]
    store.update_workspace(wid, {"accounts": ["ca_work"]})
    mail.sync("zero"), mail.sync(wid)
    records.create(wid, "filter", {"title": "Bank", "conditions": [{"field": "domain", "value": "bank.com"}]})
    assert {r["subject"] for r in mail.inbox(wid)} == {"Your statement", "Card used"}
    assert {r["subject"] for r in mail.inbox("zero")} == {"Contract", "Re: our call", "50% off"}


def test_filter_out_proposes_a_tested_rule_and_the_owner_refines_it(box, monkeypatch):
    mail.sync("zero")
    rows = {r["subject"]: r["key"] for r in mail.inbox("zero")}
    seen = []

    def propose_out(**kw):
        seen.append(kw)
        if not kw["feedback"] and not kw["comment"]:  # first a rule that misses its own conversation
            return {"title": "Bank", "match": "all", "conditions": [{"field": "subject", "op": "contains", "value": "invoice"}], "why": "Noise."}
        if not kw["comment"]:
            return {"title": "Bank", "match": "all", "conditions": [{"field": "domain", "op": "is", "value": "bank.com"}], "why": "Noise."}
        return {"title": "Bank statements", "match": "all", "conditions": [{"field": "subject", "op": "contains", "value": "statement"}], "why": "Read online."}
    monkeypatch.setattr(mail, "propose_out", propose_out)
    got = mail.filter_out(rows["Your statement"])
    assert got["ok"] and "does not catch" in seen[1]["feedback"]
    assert [h["subject"] for h in got["hides"]] == ["Card used"]  # what else it would hide
    again = mail.filter_out(rows["Your statement"], "only the statements", got)
    assert "bank.com" in seen[-1]["earlier"] and "Card used" in seen[-1]["earlier"] and seen[-1]["comment"] == "only the statements"
    assert again["hides"] == []
    made = mail.keep_out(rows["Your statement"], again["rule"], "only the statements")["filter"]
    assert made["fields"]["out"] and made["fields"]["origin"][0]["subject"] == "Your statement"
    assert "Your statement" not in {r["subject"] for r in mail.inbox("zero")} and "Card used" in {r["subject"] for r in mail.inbox("zero")}
    assert "filtered out of Zero" in mail.teaching("zero")
    wide = mail.test_out({"match": "any", "conditions": [{"field": "to", "op": "is", "value": "me@work.com"}]}, rows["50% off"])
    assert wide["ok"]  # five messages held: too few to call a rule too broad
    from swim import permissions, server
    with TestClient(server.app) as client:
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert client.post(f"/api/ws/zero/mail/{rows['50% off']}/out", json={}, headers=agent).status_code == 403


def test_outside_zero_only_its_own_people_and_their_conversations_show(box, tmp_path):
    wid = store.add_workspace(tmp_path / "acme", "Acme")["id"]
    store.update_workspace(wid, {"accounts": ["ca_work"]})
    assert mail.sync(wid) == 5
    assert mail.inbox(wid) == []  # Ada is not linked to it, and Bob's conversation has none of its people
    ada = people.find("Ada")["people"][0]
    people.update(ada["id"], {"link": wid})
    assert {r["subject"]: r["why"] for r in mail.inbox(wid)} == {"Contract": "contact"}
    records.create(wid, "filter", {"title": "Bob", "conditions": [{"field": "from", "value": "bob@x.org"}]})
    assert {r["subject"] for r in mail.inbox(wid)} == {"Contract", "Re: our call"}


def test_a_filter_is_checked_by_the_gate(home):
    with pytest.raises(records.Refused):
        records.create("zero", "filter", {"title": "Nothing", "conditions": []})
    with pytest.raises(records.Refused):
        records.create("zero", "filter", {"title": "Bad", "conditions": [{"field": "smell", "value": "x"}]})


def test_what_a_workspace_is_about(box, tmp_path):
    assert "all their mail" in mail.about(store.workspace("zero"))
    ws = store.add_workspace(tmp_path / "acme", "Acme")
    store.update_workspace(ws["id"], {"accounts": ["ca_work"]})
    side = store.add_workspace(tmp_path / "home", "Home")
    store.update_workspace(side["id"], {"accounts": ["ca_work"], "mail_about": "My household bills"})
    said = mail.about(store.workspace(ws["id"]))
    assert "has not said" in said and "Home: My household bills" in said  # what goes elsewhere
    store.update_workspace(ws["id"], {"mail_about": "Acme's banking"})
    assert mail.status(ws["id"])["about"] == "Acme's banking"
    assert "The owner says what mail belongs here: Acme's banking" in mail.about(store.workspace(ws["id"]))


def test_comments_teach_filtering_out_and_are_compacted(box, monkeypatch):
    mail.sync("zero")
    rows = {r["subject"]: r["key"] for r in mail.inbox("zero")}
    rule = {"title": "Shop", "match": "all", "conditions": [{"field": "from", "op": "is", "value": "deals@shop.com"}], "why": ""}
    mail.keep_out(rows["50% off"], rule, "  never  promotions ")
    got = mail._lessons("zero")["notes"][0]
    assert got["text"] == "never promotions" and got["do"] == "out" and got["sender"]
    assert "filtered out of Zero" in mail.teaching("zero") and "never promotions" in mail.teaching("zero")
    assert not mail.compact("zero")  # one comment: nothing to compact yet

    class Done:
        compacted = ["Never promotions.", " "]
    seen = {}
    monkeypatch.setattr("swim.steps.run", lambda step, ws, **kw: seen.update(kw) or Done)
    assert mail.compact("zero", force=True)
    assert "never promotions" in seen["comments"]
    left = mail._lessons("zero")
    assert left["lessons"] == ["Never promotions."] and left["notes"] == []
    assert mail.teaching("zero") == "- Never promotions."
    assert mail.set_lessons("zero", ["A", "", " B "])["lessons"] == ["A", "B"]
    assert mail.status("zero")["lessons"]["lessons"] == ["A", "B"]


def test_mail_api_and_agents_do_not_sort(box):
    from swim import permissions, server
    mail.sync("zero")
    with TestClient(server.app) as client:
        got = client.get("/api/ws/zero/mail").json()
        assert [c["subject"] for c in got["conversations"]][:2] == ["Contract", "Re: our call"] and got["mailboxes"] == 1
        assert client.get(f"/api/ws/zero/mail/{got['conversations'][0]['key']}").json()["subject"] == "Contract"
        one = client.get("/api/ws/zero/mail?panel=other&limit=1").json()  # the Home list: the panel on screen, a page of it
        other = [c for c in got["conversations"] if c["panel"] == "other"]  # nothing sorted by priority yet: all in Other
        assert [c["key"] for c in one["conversations"]] == [other[0]["key"]] and one["more"] == len(other) - 1
        assert one["panels"] == got["panels"] and one["panel"] == "other"
        assert client.get("/api/ws/zero/mail?panel=gone").json()["panel"] == "urgent_important"  # a panel no longer there
        status = client.get("/api/ws/zero/mail?limit=0").json()
        assert status["conversations"] == [] and status["mailboxes"] == 1
        r = client.post("/api/ws/zero/mail/check", headers={**H, "X-Swim-Agent": permissions.badge("zero", "t1")})
        assert r.status_code == 403


def test_a_conversation_opens_as_gmail_shows_it(box, monkeypatch):
    mail.sync("zero")
    ck = next(c["key"] for c in mail.inbox("zero") if c["subject"] == "Re: our call")
    ms = mail.conversation("zero", ck, whole=True)["messages"]
    assert [m["id"] for m in ms] == ["2", "s1"] and [m["me"] for m in ms] == [False, True]  # the owner's reply among them
    html = ms[1]["html"]
    assert ms[1]["attachments"] == [{"name": "a.pdf", "type": "application/pdf"}]  # the inline image is not an attachment
    assert '<a href="https://x.org">' in html and "cid:" not in html  # the HTML whole, its inline image served by Swim
    src = html.split('src="')[1].split('"')[0]
    with TestClient(__import__("swim.server").server.app) as client:
        got = client.get(src)
        assert got.status_code == 200 and got.content == b"hi" and got.headers["content-type"] == "image/png"
        assert client.get(f"/api/ws/zero/mail/message/{ms[1]['key']}").json()["html"] == html
        assert [f["name"] for f in ms[1]["files"]] == ["a.pdf"]  # the attachment, previewed and opened in the projector
        att = client.get(f"/api/ws/zero/mail/attachment/{ms[1]['key']}/0")
        assert att.status_code == 200 and att.content == b"hi" and att.headers["content-type"] == "application/pdf"
        assert "inline" in att.headers["content-disposition"] and "content-security-policy" not in att.headers  # a PDF reader needs no sandbox
        assert client.get(f"/api/ws/zero/mail/attachment/{ms[1]['key']}/1").status_code == 404
    assert mail.conversation("zero", ck)["messages"][-1]["id"] == "2"  # without `whole`, what Swim holds: no call
    def down(*a, **k):
        raise composio.Error("Composio could not be reached")
    monkeypatch.setattr(composio, "_call", down)
    store.write_json(mail._dir("zero") / "threads" / f"{ck}.json", {})
    assert [m["id"] for m in mail.conversation("zero", ck, whole=True)["messages"]] == ["2"]  # unreachable: the text held


def test_a_page_too_large_is_asked_again_smaller(box, monkeypatch):
    sizes, call = [], composio._call

    def large(method, path, body=None, query=None):
        args = (body or {}).get("arguments", {})
        if path.endswith("GMAIL_FETCH_EMAILS") and not args["query"].startswith("in:sent") and not args.get("ids_only"):
            sizes.append(args["max_results"])
            if args["max_results"] > 6:
                raise composio.Error("Composio refused (413): too large", 413)
        return call(method, path, body, query)
    monkeypatch.setattr(composio, "_call", large)
    assert mail.sync("zero") == 5 and sizes == [25, 12, 6]
    mail._change("ca_work", lambda d: d.update(seen=(NOW - timedelta(days=400)).isoformat()))  # a mailbox left for a year
    sizes.clear()
    mail.sync("zero")
    after = int(next(b["arguments"]["query"] for p, b in reversed(box) if p.endswith("GMAIL_FETCH_EMAILS")
                     and not b["arguments"]["query"].startswith("in:sent") and not b["arguments"].get("ids_only")).split()[0][6:])
    assert after >= (NOW - timedelta(days=mail.DAYS + 1)).timestamp()  # never more than 90 days back


def test_pages_are_followed_to_the_end():
    pages = {"": (list(range(25)), "a"), "a": (list(range(25, 50)), "b"), "b": (list(range(50, 60)), "")}
    assert mailboxes._paged(lambda size, token: pages[token]) == list(range(60))


def test_what_was_read_on_gmail_shows_as_read(box, monkeypatch):
    import sys
    here = sys.modules[__name__]
    monkeypatch.setattr(here, "MAIL", [gm("1", "Ada <ada@client.com>", "Contract", labels=("INBOX", "UNREAD")),
                                       gm("2", "Bob <bob@x.org>", "Re: our call", thread="tsent")])  # read on Gmail
    mail.sync("zero")
    assert {r["subject"]: r["unread"] for r in mail.inbox("zero")} == {"Contract": True, "Re: our call": False}
    here.MAIL[0] = gm("1", "Ada <ada@client.com>", "Contract")  # then read on Gmail
    monkeypatch.setattr(mail.Gmail, "fetch", staticmethod(lambda acc, since: []))  # not fetched again: only asked what is unread
    mail.sync("zero")
    assert {r["subject"]: r["unread"] for r in mail.inbox("zero")} == {"Contract": False, "Re: our call": False}


def test_archiving_archives_on_gmail_too(box):
    from swim import server
    mail.sync("zero")
    ck = next(r["key"] for r in mail.inbox("zero") if r["subject"] == "Contract")
    with TestClient(server.app) as client:
        assert client.post(f"/api/ws/zero/mail/{ck}/archive", headers=H).json()["archived"] is True
        assert box[-1] == ("/tools/execute/GMAIL_MODIFY_THREAD_LABELS", {"connected_account_id": "ca_work", "user_id": "owner",
                                                                          "arguments": {"thread_id": "t1", "remove_label_ids": ["INBOX"]}})
        assert "Contract" not in [c["subject"] for c in client.get("/api/ws/zero/mail").json()["conversations"]]
        assert [c["subject"] for c in client.get("/api/ws/zero/mail?archived=true").json()["conversations"]] == ["Contract"]
        mail.sync("zero")  # fetched again: it stays archived
        assert ck not in {r["key"] for r in mail.inbox("zero")}
        assert client.post(f"/api/ws/zero/mail/{ck}/archive?back=true", headers=H).json()["archived"] is False
        assert box[-1][1]["arguments"] == {"thread_id": "t1", "add_label_ids": ["INBOX"]}
        assert ck in {r["key"] for r in mail.inbox("zero")}


def test_read_here_is_read_on_gmail_and_unread_too(box, monkeypatch):
    from swim import server
    import sys
    monkeypatch.setattr(sys.modules[__name__], "MAIL", [gm("1", "Ada <ada@client.com>", "Contract", labels=("INBOX", "UNREAD"))])
    mail.sync("zero")
    ck = mail.inbox("zero")[0]["key"]
    with TestClient(server.app) as client:
        n = len(box)
        client.get(f"/api/ws/zero/mail/{ck}", headers={**H, "X-Swim-Agent": permissions.badge("zero", "t1")})  # an agent reading it: nothing changes
        assert mail.inbox("zero")[0]["unread"] and not [p for p, _ in box[n:] if "LABEL" in p]
        client.get(f"/api/ws/zero/mail/{ck}", headers=H)  # the owner opens it: read here and on Gmail
        assert not mail.inbox("zero")[0]["unread"]
        assert ("/tools/execute/GMAIL_MODIFY_THREAD_LABELS", {"connected_account_id": "ca_work", "user_id": "owner",
                "arguments": {"thread_id": "t1", "remove_label_ids": ["UNREAD"]}}) in box[n:]
        assert client.post(f"/api/ws/zero/mail/{ck}/read?unread=true", headers=H).status_code == 200
        assert box[-1][0].endswith("GMAIL_ADD_LABEL_TO_EMAIL")
        assert box[-1][1]["arguments"] == {"message_id": "1", "add_label_ids": ["UNREAD"], "remove_label_ids": []}
        assert mail.inbox("zero")[0]["unread"]
        mail.sync("zero")  # fetched again: still unread, as on Gmail
        assert mail.inbox("zero")[0]["unread"]


def test_a_refused_archive_changes_nothing_here(box, monkeypatch):
    mail.sync("zero")
    ck = next(r["key"] for r in mail.inbox("zero") if r["subject"] == "Contract")

    def no(*a):
        raise mail.Error("GMAIL_MODIFY_THREAD_LABELS failed: no")
    monkeypatch.setattr(mail.Gmail, "archive", staticmethod(no))
    with pytest.raises(mail.Error):
        mail.archive("zero", ck)
    assert ck in {r["key"] for r in mail.inbox("zero")}


def test_outlook_reads_its_read_state():
    m = mail.Outlook.read("ca_o", {"id": "x", "conversationId": "c", "isRead": True, "subject": "Hi",
                                   "receivedDateTime": "2026-11-12T10:00:00Z", "from": {"emailAddress": {"address": "a@b.c"}}})
    assert m["read"] is True and mail.Outlook.read("ca_o", {"id": "y"})["read"] is False


def test_archiving_a_thread_about_an_email_archives_the_email(box, monkeypatch):
    from swim import agent, history, permissions, server
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: store.get_thread(wid, tid))
    monkeypatch.setattr(history, "start", lambda wid, tid: None)
    mail.sync("zero")
    ck = {r["subject"]: r["key"] for r in mail.inbox("zero")}
    with TestClient(server.app) as client:
        assert client.post("/api/ws/zero/threads", json={"text": "Reply", "mail": "nope"}, headers=H).status_code == 404
        t = client.post("/api/ws/zero/threads", json={"text": "Answer Ada", "mail": ck["Contract"]}, headers=H).json()
        assert t["mail"] == ck["Contract"]
        # an agent archiving its thread does not reach the owner's mailbox
        agent_h = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        client.patch(f"/api/ws/zero/threads/{t['id']}", json={"archived": True}, headers=agent_h)
        assert ck["Contract"] in {r["key"] for r in mail.inbox("zero")}
        client.patch(f"/api/ws/zero/threads/{t['id']}", json={"archived": False}, headers=H)
        got = client.patch(f"/api/ws/zero/threads/{t['id']}", json={"archived": True}, headers=H).json()
        assert got["archived"] and "mail_error" not in got
        assert box[-1][1]["arguments"] == {"thread_id": "t1", "remove_label_ids": ["INBOX"]}
        assert ck["Contract"] not in {r["key"] for r in mail.inbox("zero")}

        def no(*a):
            raise mail.Error("GMAIL_MODIFY_THREAD_LABELS failed: no")
        monkeypatch.setattr(mail.Gmail, "archive", staticmethod(no))
        u = client.post("/api/ws/zero/threads", json={"text": "Call Bob", "mail": ck["Re: our call"]}, headers=H).json()
        got = client.patch(f"/api/ws/zero/threads/{u['id']}", json={"archived": True}, headers=H).json()
        assert got["archived"] and "no" in got["mail_error"]  # the thread is archived all the same


def test_a_part_reads_as_utf8_whatever_charset_it_declares():
    """Composio gives parts as UTF-8 even when they still say Windows-1252: "Très", not "TrÃ¨s"."""
    import base64
    def enc(raw):
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")
    assert mailboxes._decode(enc("Très d’accord".encode()), "Windows-1252") == "Très d’accord"
    assert mailboxes._decode(enc("Très".encode("cp1252")), "Windows-1252") == "Très"  # really in that charset
    assert mailboxes._decode(enc("Très".encode("latin-1")), "") == "Très"


def test_reply_and_forward_send_from_the_mailbox_on_the_owners_click(box):
    from swim import permissions, server
    mail.sync("zero")
    ck = next(c["key"] for c in mail.inbox("zero") if c["subject"] == "Re: our call")
    assert mail.conversation("zero", ck)["me"] == "me@work.com"
    with TestClient(server.app) as client:
        r = client.post(f"/api/ws/zero/mail/{ck}/send", json={"do": "all", "to": ["bob@x.org", "ann@x.org"], "cc": ["cc@x.org"], "text": "Yes"}, headers=H)
        assert r.json() == {"sent": True}
        assert box[-1][1]["arguments"] == {"thread_id": "tsent", "recipient_email": "bob@x.org", "extra_recipients": ["ann@x.org"],
                                           "cc": ["cc@x.org"], "message_body": "Yes", "is_html": False}
        client.post(f"/api/ws/zero/mail/{ck}/send", json={"do": "forward", "to": ["eve@y.org"], "text": "FYI"}, headers=H)
        assert box[-1][1]["arguments"] == {"message_id": "2", "recipients": ["eve@y.org"], "cc": [], "additional_text": "FYI"}
        assert client.post(f"/api/ws/zero/mail/{ck}/send", json={"do": "reply", "to": []}, headers=H).status_code == 400
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert client.post(f"/api/ws/zero/mail/{ck}/send", json={"do": "reply", "to": ["bob@x.org"]}, headers=agent).status_code == 403


def test_a_draft_is_drawn_as_a_draft_and_edited_from_its_conversation(box, monkeypatch):
    import sys

    from swim import permissions, server
    html_ = ('<div dir="ltr">Parfait!<div><br></div><div>Je vous laisse m\'envoyer l\'invitation</div></div>'
             '<div><br clear="all"></div><div class="gmail_signature">Ed<br>CEO</div>'
             '<div class="gmail_quote">On Mon, Bob wrote:<blockquote>Hi</blockquote></div>')
    draft = {**gm("d1", "Me <me@work.com>", "Re: our call", hours=0.2, thread="tsent", body="Parfait!", labels=("DRAFT",)),
             "attachmentList": [], "payload": {"mimeType": "text/html", "body": {"data": b64(html_)}}}
    monkeypatch.setattr(sys.modules[__name__], "WHOLE", WHOLE + [draft])
    mail.sync("zero")
    ck = next(c["key"] for c in mail.inbox("zero") if c["subject"] == "Re: our call")
    ms = mail.conversation("zero", ck, whole=True)["messages"]
    d = next(m for m in ms if m.get("draft"))
    assert d["draft"]["text"] == "Parfait!\n\nJe vous laisse m'envoyer l'invitation"  # no signature, no quote
    assert not any(m.get("draft") for m in ms if m is not d)
    assert mail.draft_text({"text": "Yes, Thursday.\n\n-- \nEd\n\nLe lun., Bob a écrit :\n> Hi"}) == "Yes, Thursday."

    went = []
    monkeypatch.setattr(mailboxes, "_get", lambda acc, url: {"drafts": [{"id": "r9", "message": {"id": "d1"}}]} if "/drafts" in url else {})
    monkeypatch.setattr(mailboxes, "_proxy", lambda acc, method, url, raw, kind: went.append((method, url, raw)) or {})
    monkeypatch.setattr(mailboxes, "_json", lambda acc, method, url, body=None: went.append((method, url, body)) or {})
    with TestClient(server.app) as client:
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        body = {"mk": d["key"], "to": ["bob@x.org"], "cc": [], "text": "Parfait, jeudi."}
        assert client.post(f"/api/ws/zero/mail/{ck}/redraft", json=body, headers=agent).status_code == 403
        assert client.post(f"/api/ws/zero/mail/{ck}/redraft", json=body, headers=H).json() == {"sent": False, "saved": True, "draft": "r9"}
        method, url, raw = went[-1]
        assert method == "PUT" and url.endswith("/drafts/r9?uploadType=multipart")
        assert b'"threadId": "tsent"' in raw and b"Parfait, jeudi." in raw and b"Subject: Re: our call" in raw
        client.post(f"/api/ws/zero/mail/{ck}/redraft", json={**body, "send": True}, headers=H)
        assert went[-1] == ("POST", f"{mailboxes.GMAIL}/drafts/send", {"id": "r9"})
        r = client.post(f"/api/ws/zero/mail/{ck}/redraft", json={**body, "mk": ms[0]["key"]}, headers=H)  # not a draft
        assert r.status_code == 400


def test_a_reply_is_kept_in_the_drafts_as_it_is_written(box, monkeypatch):
    """The reply form saves to the mailbox's drafts as the owner types: made once, written again by its id, sent from
    there, or discarded."""
    from swim import permissions, server
    mail.sync("zero")
    ck = next(c["key"] for c in mail.inbox("zero") if c["subject"] == "Re: our call")
    went = []
    monkeypatch.setattr(mailboxes, "_get", lambda acc, url: {})
    monkeypatch.setattr(mailboxes, "_proxy", lambda acc, method, url, raw, kind: went.append((method, url, raw)) or {"id": "r7", "message": {"id": "m7"}})
    monkeypatch.setattr(mailboxes, "_json", lambda acc, method, url, body=None: went.append((method, url, body)) or {})
    with TestClient(server.app) as client:
        body = {"to": ["bob@x.org"], "cc": [], "text": "Thursday works."}
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert client.post(f"/api/ws/zero/mail/{ck}/redraft", json=body, headers=agent).status_code == 403
        assert client.post(f"/api/ws/zero/mail/{ck}/redraft", json=body, headers=H).json()["draft"] == "r7"
        method, url, raw = went[-1]
        assert method == "POST" and url.endswith("/drafts?uploadType=multipart") and b"Thursday works." in raw and b'"threadId"' in raw
        client.post(f"/api/ws/zero/mail/{ck}/redraft", json={**body, "did": "r7", "text": "Thursday at 10."}, headers=H)
        method, url, raw = went[-1]
        assert method == "PUT" and url.endswith("/drafts/r7?uploadType=multipart") and b"Thursday at 10." in raw
        client.post(f"/api/ws/zero/mail/{ck}/redraft", json={**body, "did": "r7", "send": True}, headers=H)
        assert went[-1] == ("POST", f"{mailboxes.GMAIL}/drafts/send", {"id": "r7"})
        assert client.post(f"/api/ws/zero/mail/{ck}/redraft/drop", json={"did": "r7"}, headers=agent).status_code == 403
        assert client.post(f"/api/ws/zero/mail/{ck}/redraft/drop", json={"did": "r7"}, headers=H).json() == {"dropped": True}
        assert went[-1] == ("DELETE", f"{mailboxes.GMAIL}/drafts/r7", None)


def test_gmail_tabs_make_the_panels(box, monkeypatch):
    import sys
    here = sys.modules[__name__]
    monkeypatch.setattr(here, "MAIL", [gm("1", "Ada <ada@client.com>", "Contract", labels=("INBOX", "UNREAD", "CATEGORY_PERSONAL")),
                                       gm("2", "Shop <deals@shop.com>", "50% off", labels=("INBOX", "UNREAD", "CATEGORY_PROMOTIONS")),
                                       gm("3", "Bank <alerts@bank.com>", "Your statement", labels=("INBOX", "UNREAD", "CATEGORY_UPDATES"))])
    mail.sync("zero")
    assert {r["subject"]: r["panel"] for r in mail.inbox("zero")} == {"Contract": "primary", "50% off": "promotions", "Your statement": "updates"}
    mail._ROWS.clear()
    assert mail.unread_count("zero") == 0  # the rail counts the pressing panels by priority (test_mailprio.py): none sorted yet


def test_outlooks_other_is_a_panel():
    other = mail.Outlook.read("ca_o", {"id": "x", "conversationId": "c", "inferenceClassification": "other", "categories": ["Blue"]})
    focused = mail.Outlook.read("ca_o", {"id": "y", "conversationId": "d", "inferenceClassification": "focused"})
    assert other["labels"] == ["Blue", "OUTLOOK_OTHER"] and mail.panel(other) == "other" and mail.panel(focused) == "primary"


def test_own_gmail_labels_are_panels(box, monkeypatch):
    import sys
    here = sys.modules[__name__]
    monkeypatch.setattr(here, "MAIL", [gm("1", "Ada <ada@client.com>", "Contract", labels=("INBOX", "Label_6", "CATEGORY_UPDATES")),
                                       gm("2", "Shop <deals@shop.com>", "50% off", labels=("INBOX", "Label_99", "CATEGORY_PROMOTIONS"))])
    mail.sync("zero")
    assert {r["subject"]: r["panel"] for r in mail.inbox("zero")} == {"Contract": "label:Clients", "50% off": "promotions"}


def test_bodies_are_kept_apart_from_the_box(box, monkeypatch):
    import json
    import sys
    here = sys.modules[__name__]
    monkeypatch.setattr(here, "MAIL", [gm("1", "Bank <alerts@bank.com>", "Statement", body="Your balance is low")])
    mail.sync("zero")
    raw = json.loads(mail._path("ca_work").read_text())
    assert raw["messages"] and not any("body" in m for m in raw["messages"].values())  # what the pages read is small
    ck = mail.inbox("zero")[0]["key"]
    assert mail.conversation("zero", ck)["messages"][0]["body"] == "Your balance is low"
    f = {"match": "all", "conditions": [{"field": "body", "op": "contains", "value": "balance"}]}
    m = mail._box("zero")["messages"][mail.key("ca_work", "1")]
    assert mail.fits(f, m) and mail.fits(f, m)  # the second time from what was remembered
    mail._change("ca_work", lambda d: d["messages"][m["key"]].update(body="An older body"))  # a new body for the same key
    assert mail.body(m) == "An older body" and not mail.fits(f, m)  # what was remembered is let go


def test_an_account_is_kept_once_for_every_workspace(box, tmp_path, monkeypatch):
    import json
    acme = store.add_workspace(tmp_path / "acme", "Acme")["id"]
    store.update_workspace(acme, {"accounts": ["ca_work"]})
    n = len(box)
    assert mail.sync("zero", stale=True) == 5
    fetched = len(box) - n
    assert mail.sync(acme, stale=True) == 0 and len(box) - n == fetched  # fetched for Zero: not again for Acme
    assert not (mail._dir(acme) / "box.json").exists() and mail._path("ca_work").exists()
    ck = next(r["key"] for r in mail.inbox(acme, archived=False) + mail.inbox("zero") if r["subject"] == "Contract")
    mail._change("ca_work", lambda d: [m.update(read=False) for m in d["messages"].values()])
    mail.conversation("zero", ck)  # read in Zero: read in Acme too, as on the service
    assert all(m["read"] for m in mail._box(acme)["messages"].values() if mail._conv(m) == ck)
    # boxes kept per workspace, as before, are merged into the account's file
    k = mail.key("ca_old", "m1")
    old = {"key": k, "id": "m1", "account": "ca_old", "thread": "t", "date": NOW.isoformat(), "subject": "Old",
           "from": {"name": "Ada", "address": "ada@client.com"}, "body": "Kept", "snippet": "", "labels": ["INBOX"]}
    store.write_json(mail._dir("zero") / "box.json", {"accounts": {"ca_old": {"seen": "2026-01-01", "sent": [], "labels": {}}},
                                                       "messages": {k: {**old, "read": True}}})
    store.write_json(mail._dir(acme) / "box.json", {"accounts": {}, "messages": {k: {**old, "archived": True}}})
    held = mail._account("ca_old")
    assert held["seen"] == "2026-01-01" and held["messages"][k]["read"] and held["messages"][k]["archived"]
    assert mail.body(held["messages"][k]) == "Kept" and not (mail._dir("zero") / "box.json").exists()
    assert "body" not in json.loads(mail._path("ca_old").read_text())["messages"][k]


def test_the_rail_never_waits_for_the_inbox(box, monkeypatch):
    import sys
    import time
    monkeypatch.setattr(sys.modules[__name__], "MAIL", [gm("1", "Ada <ada@client.com>", "Contract", labels=("INBOX", "UNREAD"))])
    mail.sync("zero")
    from swim import mailprio  # the rail counts the pressing panels: the owner put it there
    ck = mail.inbox("zero")[0]
    store.write_json(mailprio._path("zero"), {"items": {ck["key"]: {"cat": "urgent", "sig": mailprio._sig(ck), "by": "you"}}})
    mail._ROWS.clear()
    assert mail.unread_count("zero", wait=False) == 0  # not made yet: made in the background
    for _ in range(100):
        if not mail._MAKING:
            break
        time.sleep(0.05)
    assert mail.unread_count("zero", wait=False) == mail.unread_count("zero") > 0


def test_what_body_filters_said_outlives_a_restart(box, monkeypatch):
    import sys
    monkeypatch.setattr(sys.modules[__name__], "MAIL", [gm("1", "Bank <alerts@bank.com>", "Statement", body="Your balance is low")])
    mail.sync("zero")
    records.create("zero", "filter", {"title": "Low", "conditions": [{"field": "body", "op": "contains", "value": "balance"}], "out": True})
    mail._ROWS.clear()
    assert mail.inbox("zero") == []  # filtered out by its body
    assert mail._hits_path().exists()
    mail._HITS.clear(), mail._HITS_STATE.update(loaded=False)  # a restart
    monkeypatch.setattr(mail, "_shard", lambda day: (_ for _ in ()).throw(AssertionError("a body was read")))
    mail._ROWS.clear()
    assert mail.inbox("zero") == []


def test_a_conversation_is_sorted_again_only_when_it_or_the_rules_change(box, monkeypatch):
    """A mail read or fetched rewrites its whole account: the other conversations keep why they show."""
    mail.sync("zero")
    shown = {r["subject"]: r["why"] for r in mail.inbox("zero")}
    sorted_ = []
    real = mail.reason
    monkeypatch.setattr(mail, "reason", lambda m, ctx: sorted_.append(m["subject"]) or real(m, ctx))
    mail._change("ca_work", lambda d: d["messages"][next(k for k, m in d["messages"].items() if m["subject"] == "50% off")]
                 ["labels"].append("STARRED"))
    mail._ROWS.clear()
    assert {r["subject"]: r["why"] for r in mail.inbox("zero")} == shown and sorted_ == ["50% off"]
    sorted_.clear()
    records.create("zero", "filter", {"title": "Shop", "conditions": [{"field": "domain", "value": "shop.com"}], "out": True})
    assert "50% off" not in {r["subject"] for r in mail.inbox("zero")} and len(sorted_) == 5


def test_the_sort_is_kept_on_disk_and_used_after_a_restart(box, monkeypatch):
    mail.sync("zero")
    rows = mail.inbox("zero")
    assert rows
    f = mail._dir("zero") / "why.json"
    assert f.exists()
    written = f.stat().st_mtime_ns
    mail._ROWS.clear()
    mail.inbox("zero")  # made again with nothing new to sort: the file is not written again
    assert f.stat().st_mtime_ns == written
    mail._WHY.clear()  # a restart: nothing in memory
    mail._ROWS.clear()
    sorted_again = []
    real = mail.reason
    monkeypatch.setattr(mail, "reason", lambda m, ctx: sorted_again.append(m["id"]) or real(m, ctx))
    assert mail.inbox("zero") == rows
    assert not sorted_again  # the file was used: nothing sorted again


def test_a_stale_or_broken_sort_file_is_ignored(box, monkeypatch):
    mail.sync("zero")
    rows = mail.inbox("zero")
    f = mail._dir("zero") / "why.json"
    for text in ("{broken", '{"stamp": [], "why": {"x": 1}}', '{"stamp": [[1, 2]], "why": {}}'):
        f.write_text(text)
        mail._WHY.clear()
        mail._ROWS.clear()
        assert mail.inbox("zero") == rows  # sorted again, same result


def test_a_read_the_service_refused_is_sent_again_at_the_next_fetch(box, monkeypatch):
    import sys
    monkeypatch.setattr(sys.modules[__name__], "MAIL", [gm("1", "Ada <ada@client.com>", "Contract", labels=("INBOX", "UNREAD"))])
    mail.sync("zero")
    ck = mail.inbox("zero")[0]["key"]
    real = mail.Gmail.mark

    def no(*a):
        raise mail.Error("down")
    monkeypatch.setattr(mail.Gmail, "mark", staticmethod(no))
    mail.conversation("zero", ck)  # opened: read here, the service refused
    assert not mail.inbox("zero")[0]["unread"]
    mail.sync("zero")  # still down: read here, as the owner did last, and still owed
    assert not mail.inbox("zero")[0]["unread"]
    sent = []
    monkeypatch.setattr(mail.Gmail, "mark", staticmethod(lambda acc, ms, read: sent.append((ms[0]["id"], read))))
    mail.sync("zero")
    assert sent == [("1", True)]  # sent again
    mail.sync("zero")
    assert sent == [("1", True)]  # and owed no more


def test_the_service_wins_when_nothing_is_owed(box, monkeypatch):
    import sys
    here = sys.modules[__name__]
    monkeypatch.setattr(here, "MAIL", [gm("1", "Ada <ada@client.com>", "Contract")])
    mail.sync("zero")
    assert not mail.inbox("zero")[0]["unread"]
    here.MAIL[0] = gm("1", "Ada <ada@client.com>", "Contract", labels=("INBOX", "UNREAD"))  # marked unread on the phone
    monkeypatch.setattr(mail.Gmail, "fetch", staticmethod(lambda acc, since: []))
    mail.sync("zero")
    assert mail.inbox("zero")[0]["unread"]


def test_the_inbox_is_sorted_in_a_process_of_its_own_with_the_same_rows(box):
    from swim import mailsort
    mail.sync("zero")
    here = mail.sort("zero")
    assert here
    mailsort.start()
    try:
        assert mailsort.sort("zero") == here
        worker = next(iter(next(iter(mailsort._state["workers"].values()))._processes.values()))
        assert worker.pid != os.getpid()
        worker.kill()  # a worker that dies: the sort is done here, and the next one starts another worker
        worker.join()
        assert mailsort.sort("zero") == here
        assert mailsort.sort("zero") == here
        alive = next(iter(next(iter(mailsort._state["workers"].values()))._processes.values()))
    finally:
        mailsort.stop()
    # Stopped before a restart, which starts the same process again: no worker is left behind. Asked of the system, not
    # of `is_alive`: the pool's own thread may collect the dead worker first, and `is_alive` then still says yes.
    from multiprocessing.connection import wait
    assert wait([alive.sentinel], 10)
    assert mailsort.sort("zero") == here  # off: sorted here, as before



def test_each_workspace_sorts_in_its_own_worker_at_most_one_per_core_to_spare(home, monkeypatch):
    from swim import mailsort
    monkeypatch.setattr(store, "workspaces", lambda: [{"id": w} for w in ("zero", "a", "b", "c")])
    monkeypatch.setattr(mailsort, "cores", lambda: 3)
    assert [mailsort._slot(w) for w in ("zero", "a", "b", "c")] == [0, 1, 2, 0]
    assert mailsort._slot("a") == mailsort._slot("a")  # always the same: its caches are there


def test_a_worker_ends_once_its_server_is_gone(monkeypatch):
    """A server killed outright leaves its workers behind: each one sees its parent change, and ends."""
    from swim import mailsort
    ended = []
    monkeypatch.setattr(mailsort.time, "sleep", lambda s: None)
    monkeypatch.setattr(mailsort.os, "_exit", lambda code: ended.append(code) or (_ for _ in ()).throw(SystemExit))
    parents = iter([4242, 4242, 1])  # the server, twice, then the system that took the worker in
    monkeypatch.setattr(mailsort.os, "getppid", lambda: next(parents))
    with pytest.raises(SystemExit):
        mailsort._orphan(4242)
    assert ended == [0]


def test_a_thread_about_a_mail_says_who_it_is_with(box):
    mail.sync("zero")
    ck = next(c["key"] for c in mail.inbox("zero") if c["subject"] == "Re: our call")
    who = mail.correspondent("zero", ck)
    theirs = next(m for m in mail.conversation("zero", ck, read=False)["messages"] if m["id"] == "2")["from"]
    assert who == (theirs["name"] or theirs["address"]) and mail.correspondent("zero", "no-such") == ""
    from swim.routes import threads
    assert threads.full(store.create_thread("zero", "Answer this", mail=ck))["mail_with"] == who
    assert "mail_with" not in threads.full(store.create_thread("zero", "No mail"))


def test_the_same_mail_in_two_mailboxes_shows_once(box, monkeypatch):
    """Sent to two of the owner's addresses (one in copy, forwarded to the other): one row, the fuller conversation."""
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"},
        {"id": "ca_home", "app": "gmail", "alias": "home", "name": "me@home.com", "status": "ACTIVE"}]})
    mail.sync("zero")
    rows = mail.inbox("zero")
    store.update_workspace("zero", {"accounts": ["ca_work", "ca_home"]})
    data = mail._load("ca_home")
    for m in mail._load("ca_work")["messages"].values():  # the home mailbox got the same mails, under other ids
        twin = {**m, "id": "h" + m["id"], "account": "ca_home", "thread": "h" + (m["thread"] or m["id"])}
        twin["key"] = mail.key("ca_home", twin["id"])
        data["messages"][twin["key"]] = twin
    mail._store("ca_home", data)
    mail._ROWS.clear()
    again = mail.inbox("zero")
    assert sorted(r["subject"] for r in again) == sorted(r["subject"] for r in rows)  # each one once
    data = mail._load("ca_home")  # a new mail that came to the home mailbox only shows its conversation there
    one = next(m for m in data["messages"].values() if m["subject"] == "Contract")
    later = {**one, "id": "hnew", "key": mail.key("ca_home", "hnew"), "date": NOW.isoformat(), "snippet": "And another"}
    data["messages"][later["key"]] = later
    mail._store("ca_home", data)
    mail._ROWS.clear()
    contract = [r for r in mail.inbox("zero") if r["subject"] == "Contract"]
    assert [r["count"] for r in contract] == [2]


def test_a_link_to_gmail_finds_its_conversation_in_swim(box, tmp_path):
    """An agent wrote Gmail's address of a mail: the page asks which conversation it is, and opens it in Swim."""
    from swim import server, sources
    mail.sync("zero")
    ck = next(r["key"] for r in mail.inbox("zero") if r["subject"] == "Contract")
    assert mail.find("zero", "t1") == ck and mail.find("zero", "1") == ck and mail.find("zero", "nope") == ""
    assert sources.read("zero", "swim:mail/zero/t1")["open"] == {"workspace": "zero", "mail": ck}  # a Gmail id as the key
    acme = store.add_workspace(tmp_path / "acme", "Acme")["id"]
    with TestClient(server.app) as client:
        assert client.get(f"/api/ws/{acme}/mail/find?id=t1", headers=H).json() == {"workspace": "zero", "key": ck}
        agent = {**H, "X-Swim-Agent": permissions.badge(acme, "t1")}
        assert client.get(f"/api/ws/{acme}/mail/find?id=t1", headers=agent).status_code == 404  # an agent: its own mail only
        assert client.get("/api/ws/zero/mail/find?id=nope", headers=H).status_code == 404
