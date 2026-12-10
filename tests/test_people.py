from datetime import date, timedelta

import pytest

from swim import auth, people, store


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)  # the server asks at start: never run the real claude command
    store.init()
    return tmp_path


def test_a_person_is_added_once(home):
    marie = people.create({"name": "Marie Dupont", "emails": ["marie@acme.com"], "company": "Acme"})
    assert people.get(marie["id"])["own"] == ["name", "company"]
    with pytest.raises(people.Known) as known:
        people.create({"name": "Marie"})  # could be her
    assert [p["id"] for p in known.value.people] == [marie["id"]]
    with pytest.raises(people.Known):
        people.create({"name": "M. D.", "emails": ["MARIE@acme.com"]})  # the same address
    other = people.create({"name": "Marie"}, force=True)
    assert len(people.everyone()) == 2 and other["id"] != marie["id"]


def test_editing_keeps_what_a_fact_was(home):
    p = people.create({"name": "Marie Dupont", "company": "Acme"})
    p = people.update(p["id"], {"company": "Globex", "tags": "investor, Lyon", "every": 90, "note": "Likes sailing"})
    assert (p["company"], p["tags"], p["every"]) == ("Globex", ["investor", "Lyon"], 90)
    assert [(h["field"], h["was"], h["now"]) for h in p["history"]] == [("company", "Acme", "Globex")]
    assert p["notes"] == f"{date.today().isoformat()}: Likes sailing"
    with pytest.raises(ValueError):
        people.update(p["id"], {"name": " "})


def test_interactions_give_last_contact_and_who_is_due(home):
    ws = store.add_workspace(home / "lambi", "Lambi")
    marie = people.create({"name": "Marie Dupont", "every": 30})
    paul = people.create({"name": "Paul Martin"})
    assert people.find(due=True)["people"][0]["id"] == marie["id"]  # a reminder and no contact yet: due
    old = (date.today() - timedelta(days=45)).isoformat()
    people.log([marie["id"], paul["id"]], "Lunch about the seed round", when=old, channel="meeting", workspace=ws["id"])
    row = people.view(marie["id"])
    assert (row["last"], row["due_in"]) == (old, -15)
    assert row["interactions"][0]["with"] == [{"id": paul["id"], "name": "Paul Martin"}]
    assert row["workspaces"] == [ws["id"]]  # linked to where it happened
    it = people.log([marie["id"]], "Call", channel="call")
    assert people.view(marie["id"])["due_in"] == 30
    assert [p["name"] for p in people.find(ws=ws["id"])["people"]] == ["Marie Dupont", "Paul Martin"]
    people.unlog(it["id"])
    assert people.view(marie["id"])["last"] == old
    with pytest.raises(ValueError):
        people.log([marie["id"]], "x", when="yesterday")


def test_search_reads_facts_notes_and_what_was_said(home):
    marie = people.create({"name": "Marie Dupont", "company": "Acme", "city": "Lyon", "tags": ["investor"]})
    paul = people.create({"name": "Paul Martin", "notes": "Met at the Lyon conference"})
    zoe = people.create({"name": "Zoé Élan", "role": "Designer"})
    people.log([zoe["id"]], "Talked about the investor deck")
    names = lambda q: [p["name"] for p in people.find(q)["people"]]
    assert names("the investor from Lyon") == ["Marie Dupont", "Paul Martin", "Zoé Élan"]
    assert names("zoe elan") == ["Zoé Élan"]
    assert names("invest") == ["Marie Dupont", "Zoé Élan"]  # the start of a word is enough
    assert names("nobody") == []
    assert paul["id"]


def test_a_source_joins_people_on_an_address_never_on_a_name(home):
    marie = people.create({"name": "Marie Dupont", "emails": ["marie@acme.com"], "company": "Acme (stealth)"})
    out = people.observe("mac", [
        {"id": "A", "name": "Dupont Marie", "emails": ["Marie@Acme.com"], "phones": ["06 12 34 56 78"], "company": "Acme", "city": "Lyon"},
        {"id": "B", "name": "Jean Dupont", "phones": ["+33 6 12 34 56 78"]},  # the same phone, another name
        {"id": "C", "name": "Paul Martin"},
        {"id": "D", "name": ""},
    ])
    assert out == {"added": 2, "updated": 1, "same": 0, "skipped": 1}
    m = people.get(marie["id"])
    assert (m["company"], m["city"], m["phones"]) == ("Acme (stealth)", "Lyon", ["06 12 34 56 78"])  # hers stays, gaps are filled
    assert people.observe("mac", [{"id": "C", "name": "Paul Martin"}]) == {"added": 0, "updated": 0, "same": 1, "skipped": 0}
    people.observe("linkedin", [{"id": "in/paul", "name": "Paul Martin", "links": ["https://www.linkedin.com/in/paul/"], "company": "Globex"}])
    assert sorted(p["name"] for p in people.everyone()) == ["Jean Dupont", "Marie Dupont", "Paul Martin", "Paul Martin"]
    assert sorted(d["why"] for d in people.duplicates()) == ["same name", "same phone"]


def test_a_source_changes_a_fact_only_when_it_saw_it_change(home):
    people.observe("linkedin", [{"id": "in/paul", "name": "Paul Martin", "company": "Globex", "links": ["linkedin.com/in/paul"]}])
    people.observe("mac", [{"id": "C", "name": "Paul Martin", "company": "Old Corp", "links": ["https://fr.linkedin.com/in/paul"]}])
    [paul] = people.everyone()
    assert paul["company"] == "Globex" and len(paul["sources"]) == 2  # the Mac's old card does not win
    people.observe("linkedin", [{"id": "in/paul", "name": "Paul Martin", "company": "Initech"}])
    [paul] = people.everyone()
    assert paul["company"] == "Initech"
    assert [(h["was"], h["now"], h["by"]) for h in paul["history"]] == [("Globex", "Initech", "linkedin")]
    people.update(paul["id"], {"company": "Initech France"})
    people.observe("linkedin", [{"id": "in/paul", "name": "Paul Martin", "company": "Hooli"}])
    assert people.get(paul["id"])["company"] == "Initech France"  # the owner's word stays


def test_merging_and_telling_apart(home):
    a = people.create({"name": "Paul Martin", "emails": ["paul@a.com"]})
    b = people.create({"name": "Paul Martin", "phones": ["0612345678"], "company": "Globex", "notes": "Sails"}, force=True)
    c = people.create({"name": "Paul Martin"}, force=True)
    friend = people.create({"name": "Zoé Élan", "relations": [{"to": b["id"], "kind": "introduced by"}]})
    people.log([b["id"], friend["id"]], "Dinner")
    assert len(people.duplicates()) == 3
    people.distinct(a["id"], c["id"])
    merged = people.merge(a["id"], b["id"])
    assert (merged["company"], merged["phones"], merged["notes"]) == ("Globex", ["0612345678"], "Sails")
    assert people.duplicates() == []  # b is folded in, and a and c were told apart
    assert people.view(a["id"])["interactions"][0]["summary"] == "Dinner"
    assert people.view(friend["id"])["relations"][0]["to"] == a["id"]
    assert people.view(a["id"])["merges"][0]["name"] == "Paul Martin"
    people.delete(a["id"])
    assert people.view(friend["id"])["relations"] == [] and people.view(friend["id"])["interactions"][0]["with"] == []


def test_a_merge_can_be_undone(home):
    a = people.create({"name": "Paul Martin", "emails": ["paul@a.com"], "notes": "Mine"})
    b = people.create({"name": "Paul Martin", "phones": ["0612345678"], "company": "Globex", "notes": "Sails", "every": 30}, force=True)
    people.observe("mac", [{"id": "B", "name": "Paul Martin", "phones": ["06 12 34 56 78"]}])  # joins b: one of them has the phone
    zoe = people.create({"name": "Zoé Élan"})
    alone = people.log([b["id"]], "Call")
    together = people.log([a["id"], b["id"], zoe["id"]], "Dinner")
    people.merge(a["id"], b["id"])
    people.update(a["id"], {"city": "Lyon"})  # written after the merge: it stays
    back = people.unmerge(people.view(a["id"])["merges"][0]["id"])
    assert back == {**b, "sources": back["sources"], "distinct": [a["id"]], "updated": back["updated"]}
    assert [s["id"] for s in back["sources"]] == ["B"]
    kept = people.view(a["id"])
    assert (kept["company"], kept["phones"], kept["notes"], kept["every"], kept["city"]) == ("", [], "Mine", 0, "Lyon")
    assert (kept["sources"], kept["merges"], kept["distinct"]) == ([], [], [b["id"]])
    by_id = {i["id"]: i["people"] for i in people.interactions()}
    assert by_id[alone["id"]] == [b["id"]] and sorted(by_id[together["id"]]) == sorted([a["id"], b["id"], zoe["id"]])
    assert people.duplicates() == []


def test_a_deleted_card_is_not_imported_again(home):
    people.observe("mac", [{"id": "A", "name": "Old Plumber"}])
    people.delete(people.everyone()[0]["id"])
    assert people.observe("mac", [{"id": "A", "name": "Old Plumber"}])["skipped"] == 1
    assert people.everyone() == []


VCARDS = """BEGIN:VCARD\r
VERSION:3.0\r
N:Dupont;Marie;;;\r
FN:Marie Dupont\r
ORG:Acme;Partnerships\r
TITLE:Head of Partnerships\r
item1.EMAIL;type=INTERNET;type=pref:marie@acme.com\r
TEL;type=CELL:+33 6 12 34 56 78\r
item2.URL;type=pref:https\\://www.linkedin.com/in/marie-\r
 dupont\r
ADR;type=WORK:;;1 rue de la Paix;Lyon;;69001;France\r
BDAY;X-APPLE-OMIT-YEAR=1604:1604-04-12\r
NOTE:Met at the fair\\, likes sailing\r
X-ABUID:ABC-1:ABPerson\r
END:VCARD\r
, BEGIN:VCARD
VERSION:3.0
N:;;;;
FN:Acme SARL
ORG:Acme SARL;
X-ABShowAs:COMPANY
END:VCARD
"""


def test_reading_vcards(home):
    marie, company = people.parse_vcards(VCARDS)
    assert marie == {"emails": ["marie@acme.com"], "phones": ["+33 6 12 34 56 78"],
                     "links": ["https://www.linkedin.com/in/marie-dupont"], "role": "Head of Partnerships", "city": "Lyon",
                     "birthday": "--04-12", "notes": "Met at the fair, likes sailing", "name": "Marie Dupont",
                     "company": "Acme", "id": "ABC-1:ABPerson"}
    assert company["name"] == ""
    assert people.observe(*people.read_file("book.vcf", VCARDS.encode())) == {"added": 1, "updated": 0, "same": 0, "skipped": 1}


LINKEDIN = """Notes:
"When exporting your connection data, you may notice that some of the email addresses are missing."

First Name,Last Name,URL,Email Address,Company,Position,Connected On
Marie,Dupont,https://www.linkedin.com/in/marie-dupont,,Globex,"VP, Partnerships",02 Mar 2019
Paul,Martin,https://www.linkedin.com/in/paul,paul@a.com,Initech,CTO,15 Jan 2024
"""


def test_reading_linkedins_export(home):
    people.observe("vcard", people.parse_vcards(VCARDS))
    source, records = people.read_file("Connections.csv", LINKEDIN.encode())
    assert source == "linkedin" and records[0]["role"] == "VP, Partnerships"
    assert people.observe(source, records) == {"added": 1, "updated": 1, "same": 0, "skipped": 0}
    assert people.observe(source, records)["same"] == 2  # again: nothing new, nothing logged twice
    marie = people.view(people.find("marie")["people"][0]["id"])
    assert (marie["company"], marie["last"]) == ("Acme", "2019-03-02")  # joined on her profile link
    assert [i["summary"] for i in marie["interactions"]] == ["Connected on LinkedIn"]
    with pytest.raises(ValueError):
        people.read_file("other.csv", b"a,b\n1,2\n")


def test_the_api_and_what_main_is_told(home):
    from fastapi.testclient import TestClient

    from swim import agent, server
    ws = store.add_workspace(home / "lambi", "Lambi")
    assert "## People" not in agent.system_prompt(ws, 4747)  # off until ticked in its Preferences
    ws = store.update_workspace(ws["id"], {"people": True})
    with TestClient(server.app) as c:
        h = {"X-Swim": "1"}
        marie = c.post("/api/people", json={"name": "Marie Dupont", "company": "Acme", "workspaces": [ws["id"]]}, headers=h).json()
        again = c.post("/api/people", json={"name": "Marie Dupont"}, headers=h)
        assert again.status_code == 409 and again.json()["people"][0]["id"] == marie["id"]
        paul = c.post("/api/people", json={"name": "Paul Martin"}, headers=h).json()
        it = c.post("/api/interactions", json={"people": [marie["id"]], "summary": "Call about pricing", "channel": "call",
                                               "workspace": ws["id"], "by": "Main"}, headers=h).json()
        assert (it["source"], it["channel"], it["workspace"]) == ("Main", "call", ws["id"])
        seen = c.patch(f"/api/people/{marie['id']}", json={"note": "Prefers mornings", "relations": [{"to": paul["id"], "kind": "introduced by"}]}, headers=h).json()
        assert seen["relations"] == [{"to": paul["id"], "kind": "introduced by", "name": "Paul Martin"}]
        assert c.get(f"/api/people/{paul['id']}").json()["incoming"] == [{"id": marie["id"], "name": "Marie Dupont", "kind": "introduced by"}]
        assert [p["name"] for p in c.get("/api/people", params={"q": "pricing", "ws": ws["id"]}).json()["people"]] == ["Marie Dupont"]
        assert c.get("/api/people", params={"ws": ws["id"]}).json()["total"] == 1
        assert c.get("/api/people").json()["total"] == 2
        up = c.post("/api/people/import?name=Connections.csv", content=LINKEDIN.encode(), headers=h).json()
        assert (up["source"], up["added"], up["duplicates"]) == ("linkedin", 2, 2)  # no address in common: the owner decides
        pair = c.get("/api/people/duplicates").json()[0]
        merged = c.post("/api/people/merge", json={"a": pair["a"]["id"], "b": pair["b"]["id"]}, headers=h).json()
        assert c.post("/api/people/unmerge", json={"text": c.get(f"/api/people/{merged['id']}").json()["merges"][0]["id"]}, headers=h).status_code == 200
        assert len(c.get("/api/people/duplicates").json()) == 1
        assert c.delete(f"/api/interactions/{it['id']}", headers=h).json() == {"ok": True}
        assert c.delete(f"/api/people/{paul['id']}", headers=h).json() == {"ok": True}
        assert c.get(f"/api/people/{paul['id']}").status_code == 404
        assert c.post("/api/people", json={"name": "X"}).status_code == 403  # no header: refused like every write
    told = agent.system_prompt(store.workspace(ws["id"]), 4747, {"id": "t1"})
    assert f'/api/people?q=<words>&ws={ws["id"]}' in told and f'"workspace": "{ws["id"]}", "thread": "t1", "by": "Main"' in told
    assert "&ws=" not in agent.system_prompt(store.workspace("zero"), 4747)


def test_what_the_owner_wrote_wins_a_merge_whichever_card_is_kept(home):
    people.observe("linkedin", [{"id": "in/marie", "name": "Marie Dupont", "company": "Globex", "role": "VP", "links": ["linkedin.com/in/marie"]}])
    [card] = people.everyone()
    mine = people.create({"name": "Marie Dupont", "company": "Acme Ventures"}, force=True)
    [pair] = people.duplicates()
    assert (pair["a"]["id"], pair["b"]["id"]) == (mine["id"], card["id"])  # the card the owner wrote on is the one kept
    one = people.merge(card["id"], mine["id"])  # even merged the other way round
    assert (one["company"], one["role"], one["own"]) == ("Acme Ventures", "VP", ["name", "company"])
    people.unmerge(people.view(card["id"])["merges"][0]["id"])
    back = people.get(card["id"])
    assert (back["company"], back["own"]) == ("Globex", [])
