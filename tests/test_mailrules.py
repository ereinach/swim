"""Mail rules (mailrules.py): the IN filters of every workspace, tested on the mail held and edited in Preferences,
and where a conversation shows and why (routing.py). Composio and Zero's read (mailread.py) are faked: nothing
reaches a real mailbox or a model."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import composio, mail, mailread, mailrules, people, permissions, records, routing, settings, store
from test_swim import H, home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)


def gm(mid, sender, subject, body="Hi", hours=1):
    return {"messageId": mid, "threadId": f"t{mid}", "sender": sender, "to": "me@work.com", "subject": subject,
            "messageText": body, "labelIds": ["INBOX"], "messageTimestamp": (NOW - timedelta(hours=hours)).isoformat()}


G = "Guillaume <guillaume@x.org>"


@pytest.fixture
def shared(home, monkeypatch):
    """One Gmail account read by Zero, Acme and Lambi; Guillaume linked to both projects, so the step decides."""
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    held = [gm("1", G, "Cinoche on Friday", "Shall we go to the cinoche?", hours=5),
            gm("2", G, "Invoice 12", "Here is the invoice for Acme.", hours=4)]
    held += [gm(f"n{i}", f"News <n{i}@noise.com>", f"Deal {i}", hours=10 + i) for i in range(8)]

    def call(method, path, body=None, query=None):
        q = (body or {}).get("arguments", {}).get("query", "")
        return {"successful": True, "data": {"messages": [] if q.startswith(("in:sent", "is:unread")) else held}}
    monkeypatch.setattr(composio, "_call", call)
    settings.set_key("COMPOSIO_API_KEY", "ak_test")
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"}]})
    for w in ("zero", acme, lambi):
        store.update_workspace(w, {"accounts": ["ca_work"]})
    people.update(people.create({"name": "Guillaume", "emails": ["guillaume@x.org"]})["id"], {"workspaces": [acme, lambi]})
    mail.sync("zero")

    def place(to, why=""):  # Zero's read, faked: each conversation by words of its text
        def judge(manifest_, context, looking_for, items):
            out = []
            for block in items.split("\n\n"):
                n = block[1:].split("]", 1)[0]
                for words, where in to.items():
                    if words in block:
                        out.append({"id": n, "kind": "person", "workspaces": where, "panel": "info", "sure": 1, "line": "", "why": why})
            return out
        monkeypatch.setattr(mailread, "judge", judge)
        mailread.read("ca_work")
        return routing.place("ca_work")
    return {"acme": acme, "lambi": lambi, "held": held, "place": place}


def cond(field, value, op="is"):
    return {"field": field, "op": op, "value": value}


def shown(wid):
    mail.sync(wid)
    return {r["subject"]: r["why"] for r in mail.inbox(wid)}


def test_a_rule_that_catches_most_mail_fails(shared):
    acme = shared["acme"]
    got = mailrules.test(acme, {"title": "Noise", "conditions": [cond("domain", "noise.com")]})
    assert not got["ok"] and "too broad" in got["why"]
    got = mailrules.test(acme, {"title": "Deal 1", "conditions": [cond("subject", "Deal 1")]})
    assert got["ok"] and got["caught"] == 1
    assert "does not catch" in mailrules.test(acme, {"title": "Deal 1", "conditions": [cond("subject", "Deal 1")]}, [("ca_work", "tn2")])["why"]


def test_the_owner_edits_a_rule_tested_first(shared, monkeypatch):
    acme, lambi = shared["acme"], shared["lambi"]
    shared["place"]({"go to the cinoche": [lambi], "invoice for Acme": [acme]})
    made = records.create(lambi, "filter", {"title": "Cinoche", "conditions": [cond("body", "cinoche", "contains")]}, by=mailrules.MAKER)
    with pytest.raises(ValueError, match="Invoice 12"):  # placed in Acme: the edit would contradict it
        mailrules.edit(lambi, made["id"], {"conditions": [cond("from", "guillaume@x.org")]})
    got = mailrules.edit(lambi, made["id"], {"title": "Cinoche nights", "conditions": [cond("subject", "cinoche", "contains"), cond("to", " ")]})
    assert got["title"] == "Cinoche nights" and len(got["conditions"]) == 1 and got["caught"] == 1
    assert mailrules.edit(lambi, made["id"], {"on": False})["on"] is False
    every = mailrules.every()
    assert [(x["workspace"], x["caught"]) for x in every] == [("Lambi", 1)]
    seen = mailrules.caught(lambi, made["id"])  # what the modal shows: the conversation, its message caught
    assert len(seen) == 1 and "cinoche" in seen[0]["subject"].lower() and any(m["hit"] for m in seen[0]["messages"])
    assert mail.conversation(lambi, seen[0]["key"], read=False)["subject"] == seen[0]["subject"]  # its page opens
    out = records.create("zero", "filter", {"title": "Shop", "conditions": [cond("domain", "noise.com")], "out": True})
    with pytest.raises(ValueError):
        mailrules.edit("zero", out["id"], {"on": False})  # Zero's OUT filters stay where they are
    assert all(x["id"] != out["id"] for x in mailrules.every())
    mailrules.remove(lambi, made["id"])
    assert records.find(lambi, "filter") == []


def test_routes_are_the_owners(shared):
    from swim import server
    lambi = shared["lambi"]
    made = records.create(lambi, "filter", {"title": "Cinoche", "conditions": [cond("body", "cinoche", "contains")]}, by=mailrules.MAKER)
    mine = {**H, "X-Swim-Agent": permissions.badge(lambi, "t1")}
    zeros = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
    with TestClient(server.app) as c:
        assert [x["id"] for x in c.get("/api/mail/rules").json()["rules"]] == [made["id"]]
        assert c.get("/api/mail/rules", headers=zeros).status_code == 200
        assert c.get("/api/mail/rules", headers=mine).status_code == 403
        assert len(c.get(f"/api/mail/rules/{lambi}/{made['id']}/caught").json()["conversations"]) == 1
        assert c.get(f"/api/mail/rules/{lambi}/{made['id']}/caught", headers=mine).status_code == 403
        assert c.get(f"/api/mail/rules/{lambi}/nope/caught").status_code == 404
        assert c.post(f"/api/mail/rules/{lambi}/{made['id']}", json={"on": False}, headers=zeros).status_code == 403
        r = c.post(f"/api/mail/rules/{lambi}/{made['id']}", json={"conditions": [cond("domain", "noise.com")]}, headers=H)
        assert r.status_code == 400 and "too broad" in r.json()["detail"]
        assert c.post(f"/api/mail/rules/{lambi}/{made['id']}", json={"on": False}, headers=H).json()["on"] is False
        assert c.delete(f"/api/mail/rules/{lambi}/{made['id']}", headers=H).json() == {"ok": True}


def test_a_conversation_says_why_it_is_where_it_is_and_one_click_moves_it(shared, monkeypatch):
    """Part of the page of a conversation: what placed it in each workspace (the step with its reason, then the rule
    Zero kept, with its conditions), and a Fix that is the list of workspaces: one more ticked puts it in both."""
    acme, lambi = shared["acme"], shared["lambi"]

    shared["place"]({"cinoche": [lambi]}, why="talks  about the cinoche")
    got = routing.where("ca_work", "t1")
    assert got["by"] == "step" and got["why"] == "talks about the cinoche" and got["at"] == [lambi]
    assert [(x["id"], x["why"]) for x in got["shown"]] == [(lambi, "placed:step")]
    assert {c["id"] for c in got["choices"]} == {acme, lambi}
    # a rule of Lambi's catches another conversation: its page names the rule
    r = records.create(lambi, "filter", {"title": "Invoices", "conditions": [{"field": "subject", "op": "contains", "value": "invoice"}]}, by="Zero")
    got = routing.where("ca_work", "t2")
    assert got["at"] == [lambi] and got["shown"][0]["rule"]["id"] == r["id"] and got["shown"][0]["rule"]["by"] == "Zero"
    # nobody takes a newsletter: Zero says so
    assert [(x["id"], x["why"]) for x in routing.where("ca_work", "tn1")["shown"]] == [("zero", "rest")]
    # one click on Acme's chip: the page sends where it is now plus Acme
    got = routing.fix("ca_work", "t1", [lambi, acme])
    assert got["by"] == "you" and set(got["at"]) == {acme, lambi} and {x["why"] for x in got["shown"]} == {"placed:you"}


def test_recent_primary_mail_from_someone_unknown_is_placed_by_the_read(shared, monkeypatch):
    """Someone linked to nothing writes about a project: Zero's read places it when it is in Primary and of the last two
    weeks. A promotion, or older mail, stays in Zero."""
    acme, lambi = shared["acme"], shared["lambi"]
    shared["held"] += [gm("s1", "Ana <ana@new.io>", "Your Acme quote", "About the Acme site.", hours=2),
                       {**gm("s2", "Shop <shop@new.io>", "Acme sale", hours=2), "labelIds": ["INBOX", "CATEGORY_PROMOTIONS"]},
                       gm("s3", "Old <old@new.io>", "Acme last month", hours=24 * 20)]
    mail.sync("zero")
    shared["place"]({"Ana": [acme], "Shop": [acme], "Old": [acme]}, why="asks for a quote")
    placed = routing.load("ca_work")["placed"]
    assert "ts1" in placed and "ts2" not in placed and "ts3" not in placed  # a promotion, or older mail, is not placed
    got = routing.where("ca_work", "ts1")
    assert got["at"] == [acme] and got["shown"][0]["why"] == "placed:step" and got["why"] == "asks for a quote"
    assert any("Acme quote" in c["subject"] for c in mail.sort(acme))
    assert not any("Acme quote" in c["subject"] for c in mail.sort("zero"))
