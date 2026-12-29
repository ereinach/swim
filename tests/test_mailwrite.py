"""The writer (mailwrite.py): HTML kept to what an email carries, a reply as HTML with its signature and its quote, the
signature asked once, who to write to, the reply H2H prepared, and AI on the owner's click. Composio and the model are faked."""
import email
from email import policy

from fastapi.testclient import TestClient

from swim import compose, mail, mailboxes, mailwrite, mime, people, permissions, richtext, store
from test_mail import box  # noqa: F401  (the fixtures)
from test_swim import H, home  # noqa: F401


def test_clean_keeps_what_an_email_carries():
    got = richtext.clean('<p onclick="x">Hi <strong>Jo</strong><script>alert(1)</script><a href="javascript:x">bad</a> '
                         '<a href="https://a.b" style="c">site</a></p><img src="https://t.co/p.gif"><img data-ref="uploads/1/a.png" alt="A">'
                         '<style>p{}</style><table><tr><td>cell</td></tr></table><u>under</u><blockquote>said')
    assert got == ('<p>Hi <strong>Jo</strong>bad <a href="https://a.b">site</a></p><img data-ref="uploads/1/a.png" alt="A" style="max-width:100%">'
                   'cell<u>under</u><blockquote>said</blockquote>')
    assert "t.co" in richtext.clean('<img src="https://t.co/p.gif">', src=True)  # a signature's logo, shown in the page


def test_plain_is_the_text_part():
    text = richtext.plain('<div>Hi <b>Jo</b>,</div><ul><li>one</li><li>two</li></ul><ol><li>first</li></ol>'
                          '<blockquote>said<br>more</blockquote><div><a href="https://a.b">the site</a></div>')
    assert text == "Hi Jo,\n- one\n- two\n1. first\n> said\n> more\nthe site (https://a.b)"


def test_mime_takes_the_writers_html_its_images_signature_and_quote(home, tmp_path):
    img = tmp_path / "chart.png"
    img.write_bytes(b"\x89PNG")
    raw = mime.build("Me <me@work.com>", ["a@b.com"], [], [], "Hello", "", {"uploads/u1/chart.png": img}, [],
                     "Ed<br>CEO", None, '<div>Hi <u>there</u></div><img data-ref="uploads/u1/chart.png" alt="chart"><script>x</script>',
                     '<div>On Mon, Bob wrote:</div><blockquote>Ping</blockquote>')
    msg = email.message_from_bytes(raw, policy=policy.default)
    html = msg.get_body(("html",)).get_content()
    text = msg.get_body(("plain",)).get_content()
    assert "<u>there</u>" in html and "<script>" not in html and 'src="cid:' in html and "data-ref" not in html
    assert html.index("gmail_signature") < html.index("gmail_quote")
    assert "Hi there" in text and "[Image: chart]" in text and "Ed\nCEO" in text and "> Ping" in text
    assert any(p.get_content_type() == "image/png" for p in msg.walk())


def test_gmail_signature_is_asked_once_and_the_owners_wins(box, monkeypatch):
    asked = []
    monkeypatch.setattr(mailboxes, "_get", lambda acc, url: asked.append(url) or {"sendAs": [
        {"isDefault": True, "sendAsEmail": "me@work.com", "displayName": "Me", "signature": "<b>Ed</b>"}]})
    assert mailboxes.Gmail.sender("ca_work") == ("Me <me@work.com>", "<b>Ed</b>")
    assert mailboxes.Gmail.sender("ca_work")[1] == "<b>Ed</b>" and len(asked) == 1  # kept: never per keystroke
    mailwrite.set_signature("ca_work", "Ed\nCEO")
    assert mailboxes.Gmail.sender("ca_work")[1] == "Ed<br>CEO" and len(asked) == 1
    assert mailwrite.signatures() == {"ca_work": "Ed\nCEO"}
    assert mailboxes.Outlook.sender("ca_out") == ("", "")
    mailwrite.set_signature("ca_out", "Ed at Outlook")
    assert mailboxes.Outlook.sender("ca_out") == ("", "Ed at Outlook")
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as client:
        boxes = client.get("/api/ws/zero/writer/boxes", headers=H).json()
        assert boxes[0]["from"] == "Me <me@work.com>" and boxes[0]["signature"] == "Ed<br>CEO"
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert client.put("/api/writer/signatures", json={"account": "ca_work", "text": ""}, headers=agent).status_code == 403
        assert client.put("/api/writer/signatures", json={"account": "ca_work", "text": ""}, headers=H).json()["signature"] == ""


def _reply_setup(box, monkeypatch):
    mail.sync("zero")
    ck = next(c["key"] for c in mail.inbox("zero") if c["subject"] == "Re: our call")
    went = []
    monkeypatch.setattr(mailboxes, "_get", lambda acc, url: {"sendAs": [{"isDefault": True, "sendAsEmail": "me@work.com", "signature": "Ed sig"}]}
                        if "sendAs" in url else {})
    monkeypatch.setattr(mailboxes, "_proxy", lambda acc, method, url, raw, kind: went.append((method, url, raw)) or {"id": "r7"})
    monkeypatch.setattr(mailboxes, "_json", lambda acc, method, url, body=None: went.append((method, url, body)) or {})
    return ck, went


def test_a_reply_goes_as_html_with_its_signature_and_quote(box, monkeypatch):
    from swim import server
    ck, went = _reply_setup(box, monkeypatch)
    with TestClient(server.app) as client:
        body = {"do": "reply", "to": ["Bob <bob@x.org>"], "html": "<div>Thursday <b>works</b>.</div>"}
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert client.post(f"/api/ws/zero/writer/{ck}/keep", json=body, headers=agent).status_code == 403
        assert client.post(f"/api/ws/zero/writer/{ck}/keep", json=body, headers=H).json()["draft"] == "r7"
        method, url, raw = went[-1]
        assert method == "POST" and url.endswith("/drafts?uploadType=multipart")
        assert b"<b>works</b>" in raw and b"Ed sig" in raw and b"gmail_quote" in raw and raw.count(b"Ed sig") == 2  # html and text, once each
        client.post(f"/api/ws/zero/writer/{ck}/keep", json={**body, "did": "r7", "sig": False, "quote": False}, headers=H)
        method, url, raw = went[-1]
        assert method == "PUT" and b"Ed sig" not in raw and b"gmail_quote" not in raw
        client.post(f"/api/ws/zero/writer/{ck}/keep", json={**body, "did": "r7", "send": True}, headers=H)
        assert went[-1] == ("POST", f"{mailboxes.GMAIL}/drafts/send", {"id": "r7"})
        r = client.post(f"/api/ws/zero/writer/{ck}/keep", json={**body, "to": [], "send": True}, headers=H)
        assert r.status_code == 400


def test_a_reply_carries_files_and_an_image_in_place(box, monkeypatch):
    ck, went = _reply_setup(box, monkeypatch)
    up = store.save_upload("zero", "deck.pdf", b"%PDF-1", "application/pdf")
    pic = store.save_upload("zero", "pic.png", b"\x89PNG", "image/png")
    ref, pref = f"uploads/{up['id']}/{up['name']}", f"uploads/{pic['id']}/{pic['name']}"
    mailwrite.keep("zero", ck, {"do": "reply", "to": ["bob@x.org"], "html": f'<div>See</div><img data-ref="{pref}" alt="pic">',
                                "attach": [ref], "send": True})
    raw = next(r for m, u, r in went if m == "POST" and "drafts" in u and isinstance(r, bytes))
    assert b"deck.pdf" in raw and b"cid:" in raw
    try:
        mailwrite.keep("zero", ck, {"do": "reply", "to": ["bob@x.org"], "html": "x", "attach": ["uploads/none/x.pdf"], "send": True})
        raise AssertionError("a file gone is said")
    except mailwrite.Error as e:
        assert "gone" in str(e)


def test_a_forward_goes_by_the_mailbox_as_text(box, monkeypatch):
    ck, went = _reply_setup(box, monkeypatch)
    calls = []
    monkeypatch.setattr(mail, "send", lambda wid, ck_, do, to, cc, text, *a: calls.append((do, to, text)) or {"sent": True})
    assert mailwrite.keep("zero", ck, {"do": "forward", "to": ["x@y.com"], "html": "<b>FYI</b>"}) == {"saved": False}
    assert mailwrite.keep("zero", ck, {"do": "forward", "to": ["x@y.com"], "html": "<b>FYI</b>", "send": True}) == {"sent": True}
    assert calls == [("forward", ["x@y.com"], "FYI")]


def test_a_draft_opened_again_gives_its_html_without_signature_nor_quote():
    m = {"html": '<div>Parfait <b>jeudi</b></div><div class="gmail_signature">Ed</div><div class="gmail_quote">On Mon</div>'}
    assert mailwrite.draft_html(m) == "<div>Parfait <b>jeudi</b></div>"
    assert mailwrite.draft_html({"html": '<div class="gmail_signature">Ed</div>'}) == ""


def test_contacts_are_who_the_owner_wrote_to_then_people(box, monkeypatch):
    from swim import directory
    store.write_json(directory._file("ca_work"), {"seen": "", "people": {
        "old@x.com": {"name": "Old", "conversations": {"t1": {"date": "2025-01-01T00:00:00"}}},
        "new@x.com": {"name": "New", "conversations": {"t2": {"date": "2026-12-01T00:00:00"}}},
        "me@work.com": {"name": "Me", "conversations": {"t3": {"date": "2026-12-02T00:00:00"}}}}})
    got = mailwrite.contacts("zero")
    assert [c["address"] for c in got] == ["new@x.com", "old@x.com", "ada@client.com"]  # the owner's own address left out
    store.write_json(directory._file("ca_work"), {"seen": "", "people": {}})
    assert len(mailwrite.contacts("zero")) == 3  # kept: made once per workspace for a while


def test_the_reply_h2h_prepared_opens_in_the_writer_and_goes_from_it(box, monkeypatch):
    from swim import h2h
    ck, went = _reply_setup(box, monkeypatch)
    t = store.create_thread("zero", "Reply to Bob")
    with store.lock:
        t = store.get_thread("zero", t["id"])
        t["messages"].append({"id": 99, "role": "agent", "text": "Here it is.", "emails": [
            {"to": ["bob@x.org"], "cc": [], "bcc": [], "subject": "Re: our call", "body": "Yes, **Thursday**.", "reply": ck}]})
        t["h2h"] = {"conv": ck, "ready": store.now()}
        store.save_thread(t)
    assert h2h.waiting(store.get_thread("zero", t["id"]))
    p = mailwrite.prepared("zero", ck)
    assert p["thread"] == t["id"] and p["message"] == 99 and "<b>Thursday</b>" in p["html"] and p["to"] == ["bob@x.org"]
    mailwrite.keep("zero", ck, {"do": "all", "to": p["to"], "html": p["html"], "send": True, "prepared": p})
    t = store.get_thread("zero", t["id"])
    assert t["messages"][-1]["emails"][0].get("sent") and not h2h.waiting(t)
    assert mailwrite.prepared("zero", ck) == {}


def test_ai_rewrites_a_passage_and_drafts_a_reply_on_the_owners_click(box, monkeypatch):
    from swim import server, steps
    mail.sync("zero")
    ck = next(c["key"] for c in mail.inbox("zero") if c["subject"] == "Contract")
    asked = []

    class Got:
        rewritten = "Thank you very much."
        reply = "Hi Ada,\n\nYes, Tuesday works.\n\nEd"

    def run(signature, ws, model="", files=None, **inputs):
        asked.append((signature.__name__, model, inputs))
        return Got()
    monkeypatch.setattr(steps, "run", run)
    Rewrite, DraftReply = type("Rewrite", (), {}), type("DraftReply", (), {})
    monkeypatch.setattr(mailwrite, "_steps", lambda: (Rewrite, DraftReply))  # DSPy's import takes seconds
    with TestClient(server.app) as client:
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        body = {"ck": ck, "passage": "thx", "instruction": "More formal"}
        assert client.post("/api/ws/zero/writer/rewrite", json=body, headers=agent).status_code == 403
        assert client.post("/api/ws/zero/writer/rewrite", json=body, headers=H).json() == {"text": "Thank you very much."}
        name, model, inputs = asked[-1]
        assert name == "Rewrite" and model == "haiku" and "Contract" in inputs["conversation"] and inputs["passage"] == "thx"
        got = client.post("/api/ws/zero/writer/draft", json={"ck": ck, "say": "yes, Tuesday"}, headers=H).json()
        assert got["text"].startswith("Hi Ada") and got["html"] == "<div>Hi Ada,</div><div><br></div><div>Yes, Tuesday works.</div><div><br></div><div>Ed</div>"
        name, model, inputs = asked[-1]
        assert name == "DraftReply" and inputs["say"] == "yes, Tuesday" and "me@work.com" in inputs["owner"]
        assert client.post("/api/ws/zero/writer/rewrite", json={**body, "passage": " "}, headers=H).status_code == 400
        assert len(asked) == 2


def test_a_new_email_from_the_sheet_goes_as_html(box, monkeypatch):
    went = []
    monkeypatch.setattr(mailboxes, "_get", lambda acc, url: {})
    monkeypatch.setattr(mailboxes, "_proxy", lambda acc, method, url, raw, kind: went.append((method, url, raw)) or {})
    compose.write("zero", "send", {"to": ["a@b.com"], "subject": "Hi", "html": "<h3>Plan</h3><ul><li>one</li></ul>", "sig": False}, "ca_work")
    method, url, raw = went[-1]
    msg = email.message_from_bytes(raw, policy=policy.default)
    assert url.endswith("messages/send?uploadType=media") and "<h3>Plan</h3>" in msg.get_body(("html",)).get_content()
    assert "- one" in msg.get_body(("plain",)).get_content()


def test_people_without_a_workspace_link_are_not_suggested_elsewhere(box, tmp_path):
    wid = store.add_workspace(tmp_path / "acme", "Acme")["id"]
    store.update_workspace(wid, {"accounts": ["ca_work"]})
    people.create({"name": "Zed", "emails": ["zed@z.com"]})
    assert "zed@z.com" not in [c["address"] for c in mailwrite.contacts(wid)]
    assert "zed@z.com" in [c["address"] for c in mailwrite.contacts("zero")]


def test_a_draft_about_meeting_reads_the_free_times_from_the_calendar(box, monkeypatch):
    from datetime import date
    from swim import calendars
    monkeypatch.setattr(calendars, "accounts", lambda ws: ["ca_work"])
    busy = [{"start": "2027-01-11T10:00", "end": "2027-01-11T12:00", "allday": False, "declined": False, "title": "Board"},
            {"start": "2027-01-11T11:30", "end": "2027-01-11T17:45", "allday": False, "declined": False, "title": "Offsite"},
            {"start": "2027-01-12T09:00", "end": "2027-01-12T18:00", "allday": False, "declined": True, "title": "Declined"},
            {"start": "2027-01-13", "end": "2027-01-13", "allday": True, "declined": False, "title": "Holiday"}]
    monkeypatch.setattr(calendars, "live", lambda ws, lo, hi: (busy, []))
    monkeypatch.setattr(calendars, "_taken", lambda ws, read, filters: read)
    monkeypatch.setattr(calendars, "_swim", lambda wid, lo, hi: [])
    got = mailwrite.free("zero", date(2027, 1, 11), 7)
    assert "- Mon 2027-01-11: 09:00-10:00" in got and "17:45" not in got.split("Mon 2027-01-11: ")[1].split("\n")[0]
    assert "- Tue 2027-01-12: 09:00-18:00" in got and "(all day: Holiday)" in got and "Sat" not in got
    monkeypatch.setattr(calendars, "accounts", lambda ws: [])
    assert mailwrite.free("zero", date(2027, 1, 11), 7) == ""
    assert mailwrite.SCHEDULING.search("Tu es dispo la semaine du 11 janvier ?")
    assert mailwrite.SCHEDULING.search("Are you available next week?") and not mailwrite.SCHEDULING.search("Here is the contract.")
