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


def test_an_email_carries_attachments_and_images_in_its_body(home, monkeypatch):  # noqa: F811
    """`attach:` and `![alt](path)` name files of the uploads or the knowledge base: the card keeps them by where they are,
    says the ones found nowhere, and the mail goes as one MIME message, the image a cid: part, the PDF attached."""
    import email
    from email import policy

    pdf = store.save_upload("zero", "devis.pdf", b"%PDF-1.4 devis")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    (store.state_dir("zero") / "knowledge").mkdir(exist_ok=True)
    (store.state_dir("zero") / "knowledge" / "grille.png").write_bytes(png)
    block = (f"```email\nto: js@example.com\nsubject: Le devis\nattach: {store.upload_path('zero', pdf['id'])}, /etc/passwd\n\n"
             "Salut JS, voir la pièce jointe et la grille ci-dessous.\n\n![La grille](grille.png)\n\nÀ bientôt\n```")
    from swim import mailboxes
    went = []
    monkeypatch.setattr(mailboxes.Gmail, "sender", staticmethod(lambda acc: ("Moi <me@example.com>", "<b>Moi</b><br>Swim")))
    monkeypatch.setattr(mailboxes, "_proxy", lambda acc, method, url, raw, kind: went.append((url, acc, raw, kind)) or {})
    monkeypatch.setattr(compose, "mailboxes", lambda wid: [{"id": "ca_1", "app": "gmail", "name": "me@example.com", "alias": "work"}])
    t = store.create_thread("zero", "Send the quote")
    t = agent._finish("zero", t["id"], block)
    m = t["messages"][-1]
    e = m["emails"][0]
    ref = f"uploads/{pdf['id']}/devis.pdf"
    assert e["attach"] == [{"ref": ref, "name": "devis.pdf", "size": 14, "type": "application/pdf"}]
    assert e["missing"] == ["/etc/passwd"]  # outside the uploads and the knowledge base: never read
    assert "![La grille](knowledge/grille.png)" in e["body"]
    assert compose.resolve("zero", "uploads/../../../../etc/passwd") is None
    with TestClient(app()) as c:
        at = f"/api/ws/zero/threads/{t['id']}/emails"
        assert c.get(f"/api/ws/zero/emails/file?ref={ref}", headers=H).content == b"%PDF-1.4 devis"
        assert c.get("/api/ws/zero/emails/file?ref=../../etc/passwd", headers=H).status_code == 404
        r = c.post(at, json={"message": m["id"], "do": "draft"}, headers=H)
        assert r.status_code == 200, r.text
        url, acc, raw, kind = went[-1]
        assert (url.endswith("/drafts?uploadType=media"), acc, kind) == (True, "ca_1", "message/rfc822")
        msg = email.message_from_bytes(raw, policy=policy.default)
        assert msg["To"] == "js@example.com" and msg["Subject"] == "Le devis" and msg["From"] == "Moi <me@example.com>"
        assert [p.get_filename() for p in msg.iter_attachments()] == ["devis.pdf"]
        html_part, text_part = msg.get_body(("html",)), msg.get_body(("plain",))
        image = next(p for p in msg.walk() if p.get_content_type() == "image/png")
        assert f'src="cid:{image["Content-ID"][1:-1]}"' in html_part.get_content() and image.get_content() == png
        assert "[Image: La grille]" in text_part.get_content() and "Swim" in text_part.get_content()
        # the owner takes the PDF off: it goes without it; Undo puts it back
        r = c.post(at, json={"message": m["id"], "do": "edit", "attach": []}, headers=H)
        assert "attach" not in next(x for x in r.json()["messages"] if x["id"] == m["id"])["emails"][0]
        r = c.post(at, json={"message": m["id"], "do": "undo"}, headers=H)
        assert next(x for x in r.json()["messages"] if x["id"] == m["id"])["emails"][0]["attach"][0]["ref"] == ref



def _conversation(monkeypatch, app_="gmail"):
    """One conversation of a ticked mailbox, its last message `m1` from Jean, for a reply to go into."""
    last = {"id": "m1", "account": "ca_1", "app": app_, "thread": "th1", "subject": "Le devis", "date": "2026-12-10T10:00:00",
            "from": {"name": "Jean", "address": "js@example.com"}}
    monkeypatch.setattr(mail, "_box", lambda wid: {"accounts": {}, "messages": {"m1": last}})
    monkeypatch.setattr(mail, "boxes", lambda ws: {"ca_1": app_})
    monkeypatch.setattr(compose, "mailboxes", lambda wid: [{"id": "ca_1", "app": app_, "name": "me@example.com", "alias": ""}])
    return mail._conv(last)


def test_a_reply_with_files_goes_into_its_gmail_conversation(home, monkeypatch):  # noqa: F811
    """A reply's files go as one message in the thread: it answers the last Message-ID, keeps the subject, and names the
    thread beside the message (Gmail's multipart upload). Sent, or left as a draft in that conversation."""
    import email
    import json as json_
    from email import policy

    from swim import mailboxes
    ck = _conversation(monkeypatch)
    pdf = store.save_upload("zero", "devis.pdf", b"%PDF-1.4 devis")
    went = []
    monkeypatch.setattr(mailboxes.Gmail, "sender", staticmethod(lambda acc: ("", "")))
    monkeypatch.setattr(mailboxes, "_get", lambda acc, url: {"payload": {"headers": [
        {"name": "Message-ID", "value": "<abc@mail.example>"}, {"name": "References", "value": "<zero@mail.example>"},
        {"name": "Subject", "value": "Le devis"}]}} if "/messages/m1?" in url else {})
    monkeypatch.setattr(mailboxes, "_proxy", lambda acc, method, url, raw, kind: went.append((url, raw, kind)) or {})
    t = agent._finish("zero", store.create_thread("zero", "Reply")["id"],
                      f"```email\nto: js@example.com\nreply: {ck}\nattach: uploads/{pdf['id']}\n\nLe voici.\n```")
    m = t["messages"][-1]
    with TestClient(app()) as c:
        r = c.post(f"/api/ws/zero/threads/{t['id']}/emails", json={"message": m["id"], "do": "send"}, headers=H)
        assert r.status_code == 200, r.text
    url, raw, kind = went[-1]
    assert url.endswith("/messages/send?uploadType=multipart") and kind.startswith("multipart/related; boundary=")
    cut = kind.split("boundary=")[1].encode()
    meta, message = raw.split(b"--" + cut)[1:3]
    assert json_.loads(meta.split(b"\r\n\r\n", 1)[1]) == {"threadId": "th1"}
    msg = email.message_from_bytes(message.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0], policy=policy.default)
    assert msg["In-Reply-To"] == "<abc@mail.example>" and msg["References"] == "<zero@mail.example> <abc@mail.example>"
    assert msg["Subject"] == "Re: Le devis" and [x.get_filename() for x in msg.iter_attachments()] == ["devis.pdf"]
    # a draft of it: left in that conversation
    mailboxes.Gmail.out("ca_1", {"to": ["js@example.com"], "cc": [], "bcc": [], "subject": "", "body": "x", "images": {},
                                 "attached": [store.upload_path("zero", pdf["id"])]}, True, reply={"id": "m1", "thread": "th1"})
    url, raw, kind = went[-1]
    assert url.endswith("/drafts?uploadType=multipart") and b'{"message": {"threadId": "th1"}}' in raw


def test_the_owner_attaches_files_to_a_new_email_of_their_own(home, monkeypatch):  # noqa: F811
    """Cmd+M: files uploaded from the sheet go by their ref; one that is not an upload or a file of the knowledge base is refused."""
    went = []
    box = type("Box", (), {"out": staticmethod(lambda acc, m, draft, reply=None: went.append((acc, m, draft)))})
    monkeypatch.setitem(mail.SERVICES, "gmail", box)
    monkeypatch.setattr(compose, "mailboxes", lambda wid: [{"id": "ca_1", "app": "gmail", "name": "me@example.com", "alias": ""}])
    up = store.save_upload("zero", "plan.pdf", b"%PDF plan")
    ref = f"uploads/{up['id']}/plan.pdf"
    with TestClient(app()) as c:
        r = c.post("/api/ws/zero/emails", json={"do": "draft", "to": "a@example.com", "subject": "Plan", "body": "Ci-joint.", "attach": [ref]}, headers=H)
        assert r.status_code == 200, r.text
        acc, m, draft = went[-1]
        assert acc == "ca_1" and draft and [f.name for f in m["attached"]] == ["plan.pdf"] and m["subject"] == "Plan"
        r = c.post("/api/ws/zero/emails", json={"do": "send", "to": "a@example.com", "attach": ["../../../etc/passwd"]}, headers=H)
        assert r.status_code == 400 and len(went) == 1


def test_outlook_puts_files_on_the_draft_then_sends_it(home, monkeypatch, tmp_path):  # noqa: F811
    """Outlook: a file that fits goes in the message, one too large for it is added to the draft (under 3 MB in one call,
    from 3 MB by an upload session, its bytes PUT in pieces), then the draft is sent. A reply is Graph's reply-all draft."""
    import base64
    import email
    from email import policy

    import pytest

    from swim import mailboxes
    calls, puts = [], []
    monkeypatch.setattr(mailboxes, "_proxy", lambda acc, method, url, raw, kind: calls.append(("mime", url, raw)) or {"id": "d1"})

    def graph(acc, method, url, body=None):
        calls.append((method, url.split("/v1.0/me")[1], body))
        return {"uploadUrl": "https://outlook.office.com/up?authtoken=x"} if url.endswith("createUploadSession") else {"id": "r1"}

    class Res:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def read(self):
            return b""

    monkeypatch.setattr(mailboxes, "_json", graph)
    monkeypatch.setattr(mailboxes.urllib.request, "urlopen", lambda req, timeout=0: puts.append(req) or Res())
    small, mid, big = tmp_path / "note.txt", tmp_path / "photo.jpg", tmp_path / "plans.pdf"
    small.write_bytes(b"hello")
    mid.write_bytes(b"j" * (2 * 1024 * 1024))
    big.write_bytes(b"x" * (mailboxes.Outlook.SMALL + 5 * 1024 * 1024))
    m = {"to": ["a@example.com"], "cc": [], "bcc": [], "subject": "S", "body": "Body", "images": {}, "attached": [small, mid, big]}
    mailboxes.Outlook.out("ca_9", m, False)
    raw = base64.b64decode(calls[0][2])
    names = [x.get_filename() for x in email.message_from_bytes(raw, policy=policy.default).iter_attachments()]
    assert calls[0][1].endswith("/v1.0/me/messages") and names == ["note.txt", "photo.jpg"] and len(raw) <= mailboxes.Outlook.MIME_ROOM
    assert calls[1] == ("POST", "/messages/d1/attachments/createUploadSession", {"AttachmentItem": {
        "attachmentType": "file", "name": "plans.pdf", "size": big.stat().st_size, "contentType": "application/pdf"}})
    size = big.stat().st_size
    assert len(puts) == -(-size // mailboxes.Outlook.CHUNK) and all(r.get_method() == "PUT" and "Authorization" not in r.headers for r in puts)
    assert puts[0].get_header("Content-range") == f"bytes 0-{mailboxes.Outlook.CHUNK - 1}/{size}"
    assert puts[-1].get_header("Content-range").endswith(f"-{size - 1}/{size}") and sum(len(r.data) for r in puts) == size
    assert calls[-1] == ("POST", "/messages/d1/send", None)  # sent once every file is on it
    # a reply: the reply-all draft, its files added one by one, left as a draft
    calls.clear()
    mailboxes.Outlook.out("ca_9", m | {"attached": [small]}, True, reply={"id": "m1"})
    assert calls[0][:2] == ("POST", "/messages/m1/createReplyAll") and calls[0][2]["comment"] == "Body"
    assert calls[0][2]["message"]["toRecipients"] == [{"emailAddress": {"address": "a@example.com"}}]
    assert calls[1][1] == "/messages/r1/attachments" and calls[1][2]["name"] == "note.txt" and len(calls) == 2  # not sent
    # an upload refused: said, and nothing sent
    calls.clear()
    monkeypatch.setattr(mailboxes.urllib.request, "urlopen", lambda req, timeout=0: (_ for _ in ()).throw(OSError("refused")))
    with pytest.raises(mailboxes.Error, match="plans.pdf could not be put on the Outlook draft"):
        mailboxes.Outlook.out("ca_9", m | {"attached": [big]}, False)
    assert not any(c[1] == "/messages/d1/send" for c in calls)
