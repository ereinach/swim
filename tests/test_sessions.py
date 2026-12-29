"""Web sessions (LinkedIn read through the desktop app), the router that places their conversations and
the weekly lines in People. The desktop app and the model are faked."""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import access, mail, people, records, routing, sessions, steps, store, weekly
from test_swim import H, home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)
ME = {"urn": "urn:li:fsd_profile:ME", "name": "Owner", "url": "https://www.linkedin.com/in/owner/"}


def who(name):
    return {"urn": f"urn:li:fsd_profile:{name}", "name": name.title(), "url": f"https://www.linkedin.com/in/{name}/"}


def conv(cid, name, hours=1, unread=0):
    return {"id": f"urn:li:msg_conversation:(urn:li:fsd_profile:ME,2-{cid})", "url": f"https://www.linkedin.com/messaging/thread/2-{cid}/",
            "title": "", "last": (NOW - timedelta(hours=hours)).isoformat(), "unread": unread, "people": [who(name)]}


def msg(mid, cid, name, text, hours=1, me=False):
    return {"id": f"urn:li:msg_message:(urn:li:fsd_profile:ME,{mid})", "conversation": f"urn:li:msg_conversation:(urn:li:fsd_profile:ME,2-{cid})",
            "date": (NOW - timedelta(hours=hours)).isoformat(), "from": ME if me else who(name), "text": text, "me": me}


CONVS = [conv("ada", "ada"), conv("bob", "bob"), conv("eve", "eve", unread=1), conv("zed", "zed")]
MSGS = [
    msg("1", "ada", "ada", "About the Acme contract", hours=3),
    msg("2", "bob", "bob", "Can we talk about Lambi and Acme?", hours=2),
    msg("3", "eve", "eve", "Hello, recruiting for a role", hours=1),
    msg("4", "zed", "zed", "Following up on our chat", hours=5),
    msg("5", "zed", "", "Sure, happy to", hours=4, me=True),
]


@pytest.fixture
def linked(home):
    """Two workspaces besides Zero, Zero signed in to LinkedIn and reading it, People with Ada (Acme) and Bob (both)."""
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    sessions.report("zero", "linkedin", True)
    sessions.switch("zero", "linkedin", True)
    sessions.push("zero", "linkedin", ME, CONVS, MSGS)
    ada = people.create({"name": "Ada", "links": ["https://linkedin.com/in/ada"]})
    bob = people.create({"name": "Bob", "links": ["linkedin.com/in/bob"]})
    people.update(ada["id"], {"workspaces": [acme]})
    people.update(bob["id"], {"workspaces": [acme, lambi]})
    return {"acme": acme, "lambi": lambi, "ada": ada["id"], "bob": bob["id"], "acc": sessions.account("zero", "linkedin")}


def shown(wid):
    mail.sync(wid)
    return {r["from"]: r["why"] for r in mail.inbox(wid)}


def test_a_session_is_read_in_zero_like_a_mailbox(linked):
    got = shown("zero")
    assert got == {"Ada": "contact", "Bob": "contact", "Eve": "rest", "Zed": "reply"}  # Zero alone reads it: all of it
    zed = next(r["key"] for r in mail.inbox("zero") if r["from"] == "Zed")
    c = mail.conversation("zero", zed, whole=True)
    assert [m["me"] for m in c["messages"]] == [False, True]  # the owner's own reply shows in the conversation
    assert c["session"] and c["app"] == "linkedin" and c["draft"] is None
    assert mail.archive("zero", c["key"])["archived"]  # here only
    unread = {m["from"]["name"]: m["read"] for m in mail._box("zero")["messages"].values()}
    assert unread["Eve"] is False and unread["Ada"] is True


def test_the_waterfall(linked):
    acme, lambi = linked["acme"], linked["lambi"]
    assert sessions.boxes(store.workspace(acme)) == {}  # not ticked: nothing
    access.grant(acme, "account", [linked["acc"]], True)
    assert sessions.boxes(store.workspace(acme)) == {linked["acc"]: "linkedin"}
    plan = sessions.plan()["profiles"]
    assert plan[acme]["copy"] == ["linkedin"] and plan["zero"]["read"] == ["linkedin"] and plan[lambi]["copy"] == []
    # a workspace's own sign-in stays its own, and keeps Zero's out
    sessions.report(lambi, "linkedin", True)
    sessions.switch(lambi, "linkedin", True)
    with pytest.raises(ValueError, match="signed in to it itself"):
        access.grant(lambi, "account", [linked["acc"]], True)
    access.grant("zero", "account", [linked["acc"]], True)  # Zero's own is on by itself: nothing to keep
    assert linked["acc"] not in store.workspace("zero").get("accounts", [])
    assert sessions.boxes(store.workspace(acme)) == {linked["acc"]: "linkedin"}  # Lambi's is never offered to Acme
    assert sessions.readers(sessions.account(lambi, "linkedin")) == [lambi]
    access.grant(acme, "account", [linked["acc"]], False)
    assert sessions.plan()["profiles"][acme]["copy"] == []
    # stopped in Zero: offered nowhere
    access.grant(acme, "account", [linked["acc"]], True)
    sessions.switch("zero", "linkedin", False)
    assert sessions.boxes(store.workspace(acme)) == {}


def test_routes(linked):
    from swim.server import app
    c = TestClient(app)
    plan = c.get("/api/sessions/plan").json()
    assert plan["services"]["linkedin"]["domains"]
    got = c.post(f"/api/sessions/{linked['acme']}/linkedin/report", json={"signed": False, "error": "Signed out of LinkedIn"}, headers=H).json()
    assert got["error"] == "Signed out of LinkedIn"
    assert c.post(f"/api/ws/{linked['acme']}/access", json={"kind": "account", "ids": [linked["acc"]], "on": True}, headers=H).json() == {"ok": True}
    assert c.get(f"/api/ws/{linked['acme']}/sessions").json()["services"][0]["granted"]
    assert c.post("/api/sessions/zero/linkedin/push", json={"me": ME, "conversations": [], "messages": [msg("7", "ada", "ada", "Hi again")]}, headers=H).json() == {"new": 1}
    assert c.post("/api/sessions/zero/nope/push", json={}, headers=H).status_code == 404
    pub = c.get("/api/ws/zero/sessions").json()["services"][0]
    assert pub["own"]["signed"] and pub["granted_to"] == [{"id": linked["acme"], "name": "Acme"}]


def test_the_directory_reads_mailboxes_only(linked):
    from swim import directory
    assert linked["acc"] in mail.boxes(store.workspace("zero"))
    assert directory._boxes("zero") == {}


def test_weekly_lines(linked, monkeypatch):
    calls = []

    class Got:
        def __init__(self, weeks):
            self.weeks = weeks

    def run(sig, ws, **inputs):
        calls.append(inputs["people"])
        blocks = inputs["people"].split("\n\n")
        return Got([weekly.Week(person=b.split(" | ")[0], lines=[f"Talked about {b.split(' | ')[1].splitlines()[0]}.", "Open: a reply."]) for b in blocks])
    monkeypatch.setattr(steps, "run", run)
    week = weekly.monday(NOW.date())
    if (NOW - timedelta(hours=5)).date() < week:  # the messages straddle a Monday: count them all
        week = weekly.monday((NOW - timedelta(hours=5)).date())
    n = weekly.write(week)
    assert n >= 1 and "Ada" in calls[0] and "About the Acme contract" in calls[0]
    mine = [i for i in people.interactions() if i["source"] == "week" and linked["ada"] in i["people"]]
    assert len(mine) == 1 and mine[0]["summary"].startswith("Talked about Ada") and mine[0]["channel"] == "linkedin"
    assert weekly.write(week) == 0  # nothing new: no step
    sessions.push("zero", "linkedin", ME, [], [msg("8", "ada", "ada", "One more thing", hours=0)])
    weekly.write(weekly.monday(NOW.date()))
    mine = [i for i in people.interactions() if i["source"] == "week" and linked["ada"] in i["people"]]
    assert len({i["ref"] for i in mine}) == len(mine)  # one line a person a week, written again in place


def test_a_shared_mailbox_is_sorted_between_workspaces(home, monkeypatch):
    """Mail goes through the router too: a contact tied to Acme no longer shows in Lambi."""
    from swim import composio, settings
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    t = (NOW - timedelta(hours=1)).isoformat()
    MAIL = [{"messageId": "1", "threadId": "t1", "sender": "Ada <ada@acme.com>", "to": "me@work.com", "subject": "Contract",
             "messageText": "Hi", "labelIds": ["INBOX"], "messageTimestamp": t},
            {"messageId": "2", "threadId": "t2", "sender": "Bob <bob@x.org>", "to": "me@work.com", "subject": "Both",
             "messageText": "Hi", "labelIds": ["INBOX"], "messageTimestamp": t}]

    def call(method, path, body=None, query=None):
        q = (body or {}).get("arguments", {}).get("query", "")
        return {"successful": True, "data": {"messages": [] if q.startswith(("in:sent", "is:unread")) else MAIL}}
    monkeypatch.setattr(composio, "_call", call)
    settings.set_key("COMPOSIO_API_KEY", "ak_test")
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"}]})
    for w in ("zero", acme, lambi):
        store.update_workspace(w, {"accounts": ["ca_work"]})
    ada = people.create({"name": "Ada", "emails": ["ada@acme.com"]})
    bob = people.create({"name": "Bob", "emails": ["bob@x.org"]})
    people.update(ada["id"], {"workspaces": [acme]})
    people.update(bob["id"], {"workspaces": [acme, lambi]})
    assert shown("zero") == {"Bob": "contact"}  # Ada went to Acme; Bob, linked to both, waits for the step
    assert shown(acme) == {"Ada": "contact"} and shown(lambi) == {}
    from swim import mailread  # Zero's read of the mail, faked: Bob's goes to Lambi
    monkeypatch.setattr(mailread, "judge", lambda m, c, l, items: [
        {"id": b[1:].split("]")[0], "kind": "person", "workspaces": [lambi], "panel": "info", "sure": 1, "line": "", "why": ""}
        for b in items.split("\n\n") if "Bob" in b])
    mailread.read("ca_work")
    assert routing.place("ca_work") == 1
    assert shown(lambi) == {"Bob": "placed:step"} and "Bob" not in shown(acme)
    routing.fix("ca_work", "t2", [acme, lambi])
    assert shown(acme)["Bob"] == "placed:you"
    # one workspace alone on a mailbox: every contact shows there, as before; the owner's word still holds
    store.update_workspace(lambi, {"accounts": []})
    assert shown(acme) == {"Ada": "contact", "Bob": "placed:you"}
    # a workspace that does not read the mailbox is offered beside the choices; picking it ticks the mailbox there first
    w = routing.where("ca_work", "t2")
    assert lambi not in [x["id"] for x in w["choices"]] and lambi in [x["id"] for x in w["others"]]
    from swim.server import app
    r = TestClient(app).post(f"/api/ws/{acme}/routing", json={"account": "ca_work", "conversation": "t2", "to": [acme, lambi], "grant": [lambi]}, headers=H)
    assert r.status_code == 200 and lambi in [x["id"] for x in r.json()["choices"]] and r.json()["others"] == []
    assert shown(lambi) == {"Bob": "placed:you"}


def test_replies_are_drafts_until_the_owner_sends(linked):
    from swim.server import app
    c = TestClient(app)
    ck = next(r["key"] for r in (mail.sync("zero") and mail.inbox("zero")) if r["from"] == "Ada")
    cid = MSGS[0]["conversation"]
    assert c.post(f"/api/ws/zero/mail/{ck}/draft", json={"text": "Sounds good"}, headers=H).json()["draft"]["text"] == "Sounds good"
    assert mail.conversation("zero", ck)["draft"]["by"] == "you"
    # an agent may draft, never send
    from swim import permissions
    badge = permissions.badge("zero", "t-1") if hasattr(permissions, "badge") else None
    if badge:
        agent = {**H, "X-Swim-Agent": badge}
        assert c.post(f"/api/ws/zero/mail/{ck}/draft", json={"text": "From Main"}, headers=agent).json()["draft"]["by"] == "agent"
        assert c.post(f"/api/ws/zero/mail/{ck}/send", json={"do": "reply", "text": "x"}, headers=agent).status_code == 403
    assert sessions.plan()["profiles"]["zero"]["send"] == {}
    c.post(f"/api/ws/zero/mail/{ck}/send", json={"do": "reply", "text": "Sounds good"}, headers=H)
    waiting = sessions.plan()["profiles"]["zero"]["send"]["linkedin"]
    assert waiting[0]["conversation"] == cid and waiting[0]["text"] == "Sounds good"
    assert mail.conversation("zero", ck)["draft"] is None and sessions.plan()["profiles"]["zero"]["now"] == ["linkedin"]
    # it failed: back as a draft, and no longer waiting
    c.post("/api/sessions/zero/linkedin/sent", json={"id": waiting[0]["id"], "ok": False, "error": "refused"}, headers=H)
    got = mail.conversation("zero", ck)
    assert got["draft"]["text"] == "Sounds good" and got["outbox"][0]["error"] == "refused"
    assert sessions.plan()["profiles"]["zero"]["send"] == {}
    with pytest.raises(mail.Error):
        mail.send("zero", ck, "forward", ["x"], [], "hi")


def test_weekly_reads_mail_and_calls_too(linked):
    from swim import calls
    ada = people.get(linked["ada"])
    people.update(ada["id"], {"emails": ["ada@acme.com"]})
    k = mail.key("ca_x", "m1")
    store.write_json(mail._dir("zero") / "box.json", {"accounts": {}, "messages": {k: {
        "key": k, "id": "m1", "account": "ca_x", "thread": "t", "date": NOW.isoformat(), "subject": "Invoice",
        "from": {"name": "Ada", "address": "ada@acme.com"}, "body": "Here it is", "snippet": ""}}})
    t = store.create_thread("zero", "A call", who="Granola")
    with store.lock:
        t = store.get_thread("zero", t["id"])
        t["messages"][0]["call"] = {"title": "Kickoff", "date": NOW.isoformat(), "speakers": {"Ada": ada["id"]}, "people": [],
                                    "chat": [{"who": "Ada", "text": "Let's start Monday"}, {"who": "me", "text": "Great"}]}
        store.save_thread(t)
    store.write_json(calls._path(), {"taken": {"g1": {"thread": t["id"], "at": NOW.isoformat(), "title": "Kickoff"}}})
    start, end = (NOW - timedelta(days=1)).isoformat(), (NOW + timedelta(days=1)).isoformat()
    assert "Invoice" in weekly._mail(start, end)[ada["id"]][0][1]
    assert "Let's start Monday" in weekly._calls(start, end)[ada["id"]][0][1]


def test_linkedin_is_listed_and_ticked_like_an_app(linked):
    from swim.server import app
    c = TestClient(app)
    got = [a for a in c.get("/api/state").json()["settings"]["accounts"]["accounts"] if a.get("web")]
    assert got[0]["id"] == linked["acc"] and got[0]["status"] == "ACTIVE" and got[0]["name"] == "Owner"
    store.update_workspace(linked["acme"], {"accounts": [linked["acc"]]})  # ticked under Apps, as Preferences does
    assert sessions.boxes(store.workspace(linked["acme"])) == {linked["acc"]: "linkedin"}
    sessions.switch("zero", "linkedin", False)
    assert sessions.accounts()[0]["status"] == "OFF" and sessions.boxes(store.workspace(linked["acme"])) == {}


def test_signing_in_turns_the_session_on(home):
    """The sign-in cookie, as the desktop app reports it, is the owner's go: LinkedIn is read at once. A Stop holds
    while signed in, until the next sign-in."""
    assert sessions.accounts() == [] and sessions.plan()["profiles"]["zero"]["read"] == []
    sessions.report("zero", "linkedin", True)
    assert sessions.accounts()[0]["status"] == "ACTIVE"
    p = sessions.plan()["profiles"]["zero"]
    assert p["read"] == ["linkedin"] and p["now"] == ["linkedin"]
    sessions.switch("zero", "linkedin", False)
    sessions.report("zero", "linkedin", True)  # still signed in: the Stop holds
    assert sessions.accounts()[0]["status"] == "OFF"
    sessions.report("zero", "linkedin", False)
    sessions.report("zero", "linkedin", True)  # signed in again
    assert sessions.accounts()[0]["status"] == "ACTIVE"


def test_settings_lists_a_workspaces_own_sign_in_as_its_own(linked):
    sessions.report(linked["acme"], "linkedin", True)
    assert [a["home"] for a in sessions.accounts()] == ["zero"]  # Preferences offer Zero's only
    own = [a for a in sessions.accounts(everywhere=True) if a["home"] == linked["acme"]]
    assert own and own[0]["id"] == sessions.account(linked["acme"], "linkedin") and own[0]["status"] == "ACTIVE"


def test_removing_a_session_signs_it_out(linked):
    sessions.remove("zero", "linkedin")
    assert not [a for a in sessions.accounts() if a["app"] == "linkedin"]
    assert sessions.plan()["profiles"]["zero"]["signout"] == ["linkedin"]
    assert not sessions.load("zero", "linkedin")["messages"]
    # the sign-in still in the browser does not turn it back on
    sessions.report("zero", "linkedin", True)
    assert not sessions.load("zero", "linkedin")["on"]
    # the desktop app signed out: a new sign-in counts again
    sessions.report("zero", "linkedin", False)
    assert sessions.plan()["profiles"]["zero"]["signout"] == []
    sessions.report("zero", "linkedin", True)
    assert sessions.load("zero", "linkedin")["on"]


def test_a_shared_mailbox_is_sorted_once_for_all_its_readers(home, monkeypatch):
    """The router sorts an account once for every workspace that reads it: each workspace shows exactly what it showed
    when each one sorted the account on its own (a fresh routing context per workspace, nothing remembered)."""
    from swim import composio, settings
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    t = NOW - timedelta(hours=3)
    senders = {"ada": "ada@acme.com", "bob": "bob@x.org", "eve": "eve@shop.com", "sam": "sam@bank.com", "zed": "zed@z.org", "cat": "cat@c.org", "rin": "rin@r.org"}
    MAIL = []
    for i, (n, a) in enumerate(senders.items()):  # two messages a conversation, the second from someone else
        for j, who_ in enumerate((a, "zed@z.org" if n not in ("zed", "rin") else a)):
            MAIL.append({"messageId": f"{n}{j}", "threadId": f"t-{n}", "sender": f"{n.title()} <{who_}>", "to": "me@work.com", "subject": f"S {n}",
                         "messageText": "Hi", "labelIds": ["INBOX"], "messageTimestamp": (t + timedelta(minutes=i * 2 + j)).isoformat()})
    monkeypatch.setattr(composio, "_call", lambda m, p, body=None, query=None: {"successful": True, "data": {"messages": [] if (body or {}).get(
        "arguments", {}).get("query", "").startswith(("in:sent", "is:unread")) else MAIL}})
    settings.set_key("COMPOSIO_API_KEY", "ak_test")
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"}]})
    for w in ("zero", acme, lambi):
        store.update_workspace(w, {"accounts": ["ca_work"]})
    for n, ws in (("ada", [acme]), ("bob", [acme, lambi]), ("cat", [lambi])):
        people.update(people.create({"name": n.title(), "emails": [senders[n]]})["id"], {"workspaces": ws})
    records.create(acme, "filter", {"title": "Bank", "conditions": [{"field": "domain", "value": "bank.com"}]})
    records.create(lambi, "filter", {"title": "Zed", "conditions": [{"field": "from", "value": "zed@z.org"}]})
    records.create("zero", "filter", {"title": "Shop", "conditions": [{"field": "domain", "value": "shop.com"}], "out": True})
    for w in ("zero", acme, lambi):
        mail.sync(w)
    routing.fix("ca_work", "t-cat", [acme])  # the owner's word wins

    def alone(wid):  # the way it was: this workspace's own context, nothing shared, nothing remembered
        box, ctx = mail._box(wid), mail._context(wid)
        r, convs = routing.context("ca_work"), {}
        for x in box["messages"].values():
            convs.setdefault(routing.thread(x), []).append(x)
        out = {}
        for m in box["messages"].values():
            why = routing._reason(wid, m, convs[routing.thread(m)], r, ctx["filters"], (m["account"], m["thread"]) in ctx["sent"])
            if why:
                out.setdefault(routing.thread(m), []).append(why)
        return {t_: w[0] for t_, w in out.items()}

    for w in ("zero", acme, lambi):
        got = {r["subject"]: r["why"] for r in mail.inbox(w)}
        want = {f"S {t_[2:]}": why for t_, why in alone(w).items()}
        assert got == want, w
    assert [r["subject"] for r in mail.inbox("zero")] == ["S rin"]  # what no one else takes
    assert mail.inbox(acme) and mail.inbox(lambi)


# ------------------------------------------------------------------ WhatsApp, read from the Mac's own app

def test_whatsapp_is_read_in_zero_only_once_switched_on(home):
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    sessions.report("zero", "whatsapp", True)  # the desktop app found WhatsApp Desktop: no go by itself
    assert not sessions.head("zero", "whatsapp")["on"]
    assert "whatsapp" not in sessions.plan()["profiles"]["zero"]["read"]
    sessions.switch("zero", "whatsapp", True)
    plan = sessions.plan()
    assert "whatsapp" in plan["profiles"]["zero"]["read"] and plan["services"]["whatsapp"]["local"]
    assert "whatsapp" not in plan["profiles"][acme]["read"] + plan["profiles"][acme]["copy"]
    assert all(r["own"]["service"] != "whatsapp" for r in sessions.public(acme)["services"])
    with pytest.raises(sessions.Error):
        sessions.switch(acme, "whatsapp", True)


def test_whatsapp_messages_show_in_the_inbox_and_find_people_by_phone(home):
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    sessions.switch("zero", "whatsapp", True)
    sessions.report("zero", "whatsapp", True)
    jid = "33612345678@s.whatsapp.net"
    sessions.push("zero", "whatsapp", {"name": "Me"},
                  [{"id": jid, "title": "Jean", "last": NOW.isoformat(), "unread": 1, "url": "whatsapp://send?phone=33612345678",
                    "people": [{"urn": "+33612345678", "name": "Jean"}]}],
                  [{"id": jid + "/A1", "conversation": jid, "date": NOW.isoformat(), "text": "On se voit jeudi ?",
                    "from": {"urn": "+33612345678", "name": "Jean"}, "me": False}])
    jean = people.create({"name": "Jean", "phones": ["+33 6 12 34 56 78"]})
    people.update(jean["id"], {"workspaces": [acme]})
    assert routing.by_address()["+33612345678"]["id"] == jean["id"]
    assert routing._intl("06 12 34 56 78") == "" and routing._intl("0033 6 12 34 56 78") == "+33612345678"
    m = mail.Session.every(sessions.account("zero", "whatsapp"))[0]
    assert m["app"] == "whatsapp" and m["from"]["address"] == "+33612345678" and m["labels"] == ["WHATSAPP"]
    sessions.send(sessions.account("zero", "whatsapp"), jid, "Oui, 10h")
    assert sessions.plan()["profiles"]["zero"]["send"]["whatsapp"][0]["conversation"] == jid


def test_a_look_that_brought_nothing_new_says_so_and_the_plan_reads_no_whole_file(home, monkeypatch):
    """The desktop app looks every 15 minutes and asks for the plan every minute: a push that brought the same as the
    last one says nothing changed (no Inbox fetch after it), and the plan reads each session's head, kept while its
    file is the same, never the whole file again."""
    monkeypatch.setattr(store, "RACY", 0)
    sessions.report("zero", "linkedin", True)
    sessions.switch("zero", "linkedin", True)
    assert sessions.push("zero", "linkedin", ME, CONVS, MSGS) == (5, True)
    assert sessions.push("zero", "linkedin", ME, CONVS, MSGS) == (0, False)  # the same look again
    assert sessions.push("zero", "linkedin", ME, [{**CONVS[0], "unread": 2}], []) == (0, True)  # read state moved
    assert sessions.head("zero", "linkedin")["seen"]  # still said when it was last read
    sessions.plan()
    loaded = []
    real = store.read_json
    monkeypatch.setattr(store, "read_json", lambda p, d=None: (loaded.append(p.name) if p.parent.name == "sessions" else None) or real(p, d))
    plan = sessions.plan()
    assert plan["profiles"]["zero"]["read"] == ["linkedin"] and loaded == []  # kept: no session file read
    assert plan["profiles"]["zero"]["now"] == []
    sessions.read_now("zero", "linkedin")  # the file changed: its head is read again
    assert sessions.plan()["profiles"]["zero"]["now"] == ["linkedin"] and "linkedin.json" in loaded


def test_x_and_instagram_are_read_and_shared_like_linkedin(home):
    """X's and Instagram's messages: signed in to in Zero, read there, and Zero's sign-in copied into a workspace that ticks it."""
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    for service in ("x", "instagram"):
        sessions.report("zero", service, True)
    plan = sessions.plan()
    assert {"x", "instagram"} <= set(plan["profiles"]["zero"]["read"]) and plan["services"]["x"]["reads"]
    access.grant(acme, "account", [sessions.account("zero", "instagram")], True)
    plan = sessions.plan()
    assert plan["profiles"][acme]["copy"] == ["instagram"]
    sessions.push("zero", "instagram", {"urn": "1", "name": "Owner", "url": "https://www.instagram.com/owner/"},
                  [{"id": "t1", "url": "https://www.instagram.com/direct/t/t1/", "title": "", "last": NOW.isoformat(), "unread": 1,
                    "people": [{"urn": "2", "name": "Ada", "url": "https://www.instagram.com/ada/"}]}],
                  [{"id": "i1", "conversation": "t1", "date": NOW.isoformat(), "from": {"urn": "2", "name": "Ada"}, "text": "Hello"}])
    assert sessions.boxes(store.workspace(acme)) == {sessions.account("zero", "instagram"): "instagram"}
    assert [m["text"] for m in sessions.messages(sessions.account("zero", "instagram"))] == ["Hello"]


def test_facebook_is_signed_in_to_for_browsing_only(home):
    """Facebook's sign-in is said and shared, so the workspace's browser opens Facebook as the owner, but nothing is read."""
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    sessions.report("zero", "facebook", True)
    plan = sessions.plan()
    assert "facebook" not in plan["profiles"]["zero"]["read"] and plan["services"]["facebook"]["reads"] is False
    row = next(a for a in sessions.accounts() if a["app"] == "facebook")
    assert row["status"] == "ACTIVE" and row["reads"] is False
    access.grant(acme, "account", [sessions.account("zero", "facebook")], True)
    assert sessions.plan()["profiles"][acme]["copy"] == ["facebook"]
    own = next(r["own"] for r in sessions.public(acme)["services"] if r["own"]["service"] == "facebook")
    assert own["reads"] is False
