"""Mail search: the mail held searched at once (bodies, operators), the mailbox's own search on the owner's ask, and a
conversation it found opened, archived and answered though Swim does not hold it. Composio is faked."""
import pytest
from fastapi.testclient import TestClient

import test_mail
from swim import composio, mail, mailboxes, mailsearch, permissions, store
from test_mail import H, box, acme, gm, home  # noqa: F401  (the fixtures)

# Mail Gmail holds and Swim does not: older than the 90 days kept.
OLD = [gm("o1", "Ada <ada@client.com>", "The old contract", hours=24 * 400, thread="told", body="Signed in 2025", labels=("INBOX", "UNREAD")),
       gm("o2", "Zed <zed@else.com>", "Old offer", hours=24 * 500, thread="tzed")]


@pytest.fixture
def gmail(box, monkeypatch):
    """The box's Gmail, whose search answers OLD (and the held Contract) for "contract"."""
    monkeypatch.setattr(test_mail, "MAIL", [*test_mail.MAIL[:4], gm("6", "Équipe <team@x.org>", "Kickoff", body="The Équipe invoice is attached")])
    asked, faked = [], composio._call
    mailsearch.forget()

    def call(method, path, body=None, query=None):
        slug, args = path.rsplit("/", 1)[-1], (body or {}).get("arguments", {})
        if slug == "GMAIL_FETCH_EMAILS" and args.get("query") in ("contract", "offer"):
            asked.append(args)
            got = [m for m in [*test_mail.MAIL, *OLD] if args["query"] in m["subject"].lower()]
            return {"successful": True, "data": {"messages": got, **({} if args.get("page_token") else {"nextPageToken": "p2"})}}
        if slug == "GMAIL_FETCH_MESSAGE_BY_THREAD_ID" and args["thread_id"] in ("told", "tzed", "0ab0ab0ab0ab"):
            t = "told" if args["thread_id"] == "0ab0ab0ab0ab" else args["thread_id"]  # a link's id: the thread's
            return {"successful": True, "data": {"messages": [m for m in OLD if m["threadId"] == t]}}
        if slug == "GMAIL_FETCH_MESSAGE_BY_THREAD_ID" and args["thread_id"] == "fff000fff000":
            return {"successful": False, "error": "not found"}
        return faked(method, path, body, query)
    monkeypatch.setattr(composio, "_call", call)
    mail.sync("zero")
    return asked


def keys(wid, q):
    got, _ = mailsearch.local(wid, q, mail._made(wid)[2])
    return {r["subject"] for r in mail.inbox(wid) if r["key"] in got}


def test_a_search_looks_in_the_bodies_and_takes_a_few_operators(gmail):
    assert keys("zero", "invoice") == {"Kickoff"}  # in its body only
    assert keys("zero", "equipe invoice") == keys("zero", "ÉQUIPE") == {"Kickoff"}  # accents and case aside
    assert keys("zero", "from:ada") == {"Contract"} and keys("zero", "from:bank.com") == {"Your statement"}
    assert keys("zero", "subject:call") == {"Re: our call"} and keys("zero", "to:me@work.com") == keys("zero", "")
    assert keys("zero", '"our call"') == {"Re: our call"} and keys("zero", "has:attachment kickoff") == {"Kickoff"}
    assert keys("zero", "is:unread") == set() and keys("zero", "is:read") == keys("zero", "")  # all read on Gmail
    _, said = mailsearch.local("zero", "before:2020 contract", mail._made("zero")[2])
    assert said["unsupported"] == ["before:"] and said["mailboxes"][0]["app"] == "gmail"


def test_a_search_asked_again_reads_nothing_again(gmail, monkeypatch):
    rows = mail._made("zero")[2]
    first = mailsearch.local("zero", "invoice", rows)
    monkeypatch.setattr(mailsearch, "_low", lambda p: (_ for _ in ()).throw(AssertionError("read again")))
    assert mailsearch.local("zero", "invoice", rows) is not None and mailsearch.local("zero", "invoice", rows)[0] == first[0]


def test_bodies_stop_when_their_time_is_up(gmail):
    got, partial = mailsearch.bodies(["invoice"], {}, budget=-1)
    assert partial and got == {"invoice": set()}


def test_the_mailbox_search_runs_on_the_owners_ask_only(gmail):
    from swim import server
    with TestClient(server.app) as client:
        assert client.post("/api/ws/zero/mail/search", json={"q": "contract"},
                           headers={**H, "X-Swim-Agent": permissions.badge("zero", "t1")}).status_code == 403
        assert not gmail  # an agent's call reached no mailbox
        got = client.post("/api/ws/zero/mail/search", json={"q": "contract"}, headers=H).json()
        assert [(r["subject"], r["held"]) for r in got["rows"]] == [("Contract", True), ("The old contract", False)]
        assert got["more"] == {"ca_work": "p2"} and gmail[-1]["query"] == "contract" and gmail[-1]["verbose"] is False
        client.post("/api/ws/zero/mail/search", json={"q": "contract"}, headers=H)
        assert len(gmail) == 1  # asked again: kept
        client.post("/api/ws/zero/mail/search", json={"q": "contract", "more": got["more"]}, headers=H)
        assert gmail[-1]["page_token"] == "p2"
        # the local search's answer says which mailboxes it may ask
        assert client.get("/api/ws/zero/mail?q=contract").json()["search"]["mailboxes"][0]["label"] == "me@work.com"


def test_an_old_conversation_found_opens_and_is_archived_and_answered(gmail, box):
    from swim import server
    held = mail._stat(mail._path("ca_work"))
    with TestClient(server.app) as client:
        ck = next(r["key"] for r in client.post("/api/ws/zero/mail/search", json={"q": "contract"}, headers=H).json()["rows"] if not r["held"])
        c = client.get(f"/api/ws/zero/mail/{ck}").json()
        assert c["found"] and c["subject"] == "The old contract" and c["prio"] is None and c["placed"] is None
        assert [m["id"] for m in c["messages"]] == ["o1"] and c["messages"][0]["read"] is True
        assert any(p == "/tools/execute/GMAIL_MODIFY_THREAD_LABELS" and b["arguments"].get("remove_label_ids") == ["UNREAD"] for p, b in box)
        assert client.post(f"/api/ws/zero/mail/{ck}/archive", headers=H).json()["archived"] is True
        assert box[-1][1]["arguments"] == {"thread_id": "told", "remove_label_ids": ["INBOX"]}
        assert client.post(f"/api/ws/zero/mail/{ck}/send", json={"do": "reply", "to": ["ada@client.com"], "text": "Hi"}, headers=H).json()["sent"]
        assert box[-1][0] == "/tools/execute/GMAIL_REPLY_TO_THREAD" and box[-1][1]["arguments"]["thread_id"] == "told"
    assert mail._stat(mail._path("ca_work")) == held  # the 90-day box is not touched
    assert ck not in {r["key"] for r in mail.inbox("zero")} and ck not in {r["key"] for r in mail.inbox("zero", True)}


def test_a_project_sees_only_what_it_already_takes(gmail, acme):
    from swim import server
    mail.sync(acme)
    with TestClient(server.app) as client:
        rows = client.post(f"/api/ws/{acme}/mail/search", json={"q": "contract"}, headers=H).json()["rows"]
        assert {r["subject"] for r in rows} == {"Contract", "The old contract"}  # Ada writes to Acme
        assert client.post(f"/api/ws/{acme}/mail/search", json={"q": "offer"}, headers=H).json()["rows"] == []  # Zed: Zero only
        zed = mailboxes.key("ca_work", "tzed")
        assert client.get(f"/api/ws/{acme}/mail/{zed}").status_code == 404
        store.update_workspace("zero", {"accounts": ["ca_work"]})
        assert [r["subject"] for r in client.post("/api/ws/zero/mail/search", json={"q": "offer"}, headers=H).json()["rows"]] == ["Old offer"]


def test_a_gmail_link_to_old_mail_opens_in_swim(gmail):
    from swim import server
    with TestClient(server.app) as client:
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert client.get("/api/ws/zero/mail/find?id=0ab0ab0ab0ab", headers=agent).status_code == 404  # an agent: never asked
        assert client.get("/api/ws/zero/mail/find?id=fff000fff000", headers=H).status_code == 404  # Gmail does not know it
        got = client.get("/api/ws/zero/mail/find?id=0ab0ab0ab0ab", headers=H).json()
        assert got == {"workspace": "zero", "key": mailboxes.key("ca_work", "told")}
        assert client.get(f"/api/ws/zero/mail/{got['key']}").json()["subject"] == "The old contract"


def test_outlook_search_writes_gmails_operators_as_its_own(monkeypatch):
    asked = []
    monkeypatch.setattr(mailboxes, "_json", lambda acc, method, url, body=None: asked.append(url) or {"value": [
        {"id": "m1", "conversationId": "c1", "subject": "Hi", "from": {"emailAddress": {"name": "A", "address": "a@x.org"}},
         "receivedDateTime": "2024-01-01T10:00:00Z", "isRead": True}], "@odata.nextLink": mailboxes.GRAPH + "/messages?$skiptoken=2"})
    got, more = mailboxes.Outlook.search("ca_o", "has:attachment is:unread from:a@x.org")
    assert "hasattachments%3Atrue%20isread%3Afalse%20from%3Aa%40x.org" in asked[0] and "%24top=25" in asked[0]
    assert got[0]["thread"] == "c1" and more.endswith("skiptoken=2")
    mailboxes.Outlook.search("ca_o", "x", more)
    assert asked[-1] == more  # the next page is the address Graph gave


def test_a_word_in_a_days_file_names_its_body_and_old_days_wait_for_room(home, monkeypatch):
    import json
    mailsearch.forget()
    d = mail._bodies()
    d.mkdir(parents=True, exist_ok=True)
    (d / "2026-12-01.json").write_text(json.dumps({"k1": 'Le "devis" est prêt', "k2": "Rien ici", "k3": "Le Devis, encore"}, ensure_ascii=False))
    (d / "2026-12-02.json").write_text(json.dumps({"k4": "Équipe: devis signé"}, ensure_ascii=False))
    of = {"k1": "c1", "k2": "c2", "k3": "c3", "k4": "c4"}
    got, partial = mailsearch.bodies(["devis", "equipe", '"devis"', "pret"], of)
    assert got == {"devis": {"c1", "c3", "c4"}, "equipe": {"c4"}, '"devis"': {"c1"}, "pret": {"c1"}} and partial == ""
    monkeypatch.setattr(mailsearch, "LOW_MAX", len(mailsearch._LOW[str(d / "2026-12-02.json")][1]) + 2 * 1024 * 1024 - 1)
    mailsearch.forget()
    assert mailsearch.bodies(["devis"], of) == ({"devis": {"c4"}}, "2026-12-01")  # the room is full: older days wait
    assert list(mailsearch._LOW) == [str(d / "2026-12-02.json")]
