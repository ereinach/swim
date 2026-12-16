"""Zero reads each new mail once (mailread.py): one step, guided by the mail manifest, says its kind, its workspaces
and its panel; Python keeps cold mail out of projects and never calls someone the owner knows cold; the owner's
corrections are lessons in the manifest. Composio and the step are faked."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import composio, mail, mailprio, mailread, mailrules, people, permissions, records, routing, settings, solicit, store
from test_swim import H, home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)


def gm(mid, sender, subject, body="Hi", hours=1, labels=("INBOX",)):
    return {"messageId": mid, "threadId": f"t{mid}", "sender": sender, "to": "me@work.com", "subject": subject,
            "messageText": body, "labelIds": list(labels), "messageTimestamp": (NOW - timedelta(hours=hours)).isoformat()}


def fake(monkeypatch, say):
    """The step: `say(subject, block)` gives a verdict's fields (kind, workspaces, panel…), or None to leave it out."""
    seen = []

    def judge(manifest_, context, looking_for, items):
        seen.append({"manifest": manifest_, "context": context, "looking_for": looking_for, "items": items})
        out = []
        for block in items.split("\n\n"):
            n = block[1:].split("]", 1)[0]
            subject = block.split("subject: ", 1)[1].split("\n", 1)[0]
            got = say(subject, block)
            if got is not None:
                out.append({"id": n, "kind": "person", "workspaces": [], "panel": "info", "sure": 0.95, "line": "", "why": subject, **got})
        return out
    monkeypatch.setattr(mailread, "judge", judge)
    return seen


@pytest.fixture
def shared(home, monkeypatch):
    """One Gmail account read by Zero, Acme and Lambi. Guillaume is linked to both projects; the rest are strangers."""
    acme = store.add_workspace(home / "acme", "Acme")["id"]
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    store.update_workspace(acme, {"mail_about": "Acme's clients and the Acme site."})
    held = [gm("1", "Guillaume <guillaume@x.org>", "Cinoche on Friday", "Shall we go to the cinoche?", hours=5),
            gm("2", "Guillaume <guillaume@x.org>", "Invoice 12", "Here is the invoice for Acme.", hours=4),
            gm("3", "Josh <josh@trygrowthcore.com>", "Acme growth", "We help companies like Acme grow 10x.", hours=3),
            gm("4", "Ana <ana@new.io>", "Your Acme quote", "About the Acme site.", hours=2),
            gm("5", "Zoe <zoe@x.org>", "Acme intro", "Guillaume told me about Acme.", hours=1)]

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
    return {"acme": acme, "lambi": lambi, "held": held}


def subjects(wid):
    mail._ROWS.clear()
    return {r["subject"] for r in mail.sort(wid)}


def test_the_manifest_is_written_from_the_workspaces_and_grows_with_them(shared, home):
    text = mailread.manifest()
    assert "## Kinds" in text and "## Priority" in text and text.rstrip().endswith("## Lessons")
    assert "### Acme (`" + shared["acme"] + "`)\n\nAcme's clients and the Acme site." in text
    assert f"(`{shared['lambi']}`)" in text and "(`zero`)" not in text
    assert not mailread.ensure()  # nothing to add
    late = store.add_workspace(home / "late", "Late")["id"]
    store.update_workspace(late, {"accounts": ["ca_work"]})
    assert mailread.ensure()
    text = mailread.manifest()
    assert text.index(f"(`{late}`)") < text.index("## Lessons")
    mailread.lesson("Pitches for growth services are cold.")
    mailread.lesson("Mail like “X” from Y is Important, not Information.")
    mailread.lesson("Mail like “X” from Y is Important, not Information: Y is a client", then="Mail like “X” from Y")
    assert mailread.lessons() == ["Pitches for growth services are cold.", "Mail like “X” from Y is Important, not Information: Y is a client"]
    assert f"(`{late}`)" in mailread.manifest()  # the rest of the page stays as it was


def test_one_read_says_kind_workspaces_and_panel_and_python_keeps_cold_mail_out(shared, monkeypatch):
    acme, lambi = shared["acme"], shared["lambi"]
    records.create(acme, "task", {"title": "Send the Acme quote", "due": "2026-12-20"})

    def say(subject, block):
        if "growth" in subject:  # cold, and the step even says Acme: Python keeps it in Zero
            return {"kind": "cold", "workspaces": [acme], "panel": "urgent"}
        if "Invoice" in subject:
            return {"kind": "person", "workspaces": [acme, "nope"], "panel": "invoices"}
        if "Cinoche" in subject:
            return {"kind": "person", "workspaces": [lambi], "panel": "important"}
        if "quote" in subject:
            return {"kind": "lead", "workspaces": [acme], "panel": "urgent_important"}
        return {"kind": "cold", "workspaces": [acme], "panel": "info"}  # Zoe: at a domain someone in People writes from
    seen = fake(monkeypatch, say)
    assert mailread.read("ca_work") == 5
    one = seen[0]
    assert "## Kinds" in one["manifest"] and "Send the Acme quote (" + acme + "), due 2026-12-20" in one["context"]
    assert "(a stranger)" in one["items"] and "in People, linked to: " in one["items"]
    assert "not in People, but someone at x.org is" in one["items"]
    items = mailread.load("ca_work")["items"]
    assert items["t3"]["kind"] == "cold" and items["t3"]["to"] == [] and items["t3"]["cat"] == "info"
    assert items["t5"]["kind"] == "person"  # someone at a known domain is never cold
    assert items["t2"]["to"] == [acme] and items["t2"]["cat"] == "invoices"
    assert mailread.read("ca_work") == 0  # read once
    # the sort between workspaces goes where the read said
    assert routing.place("ca_work") >= 3
    assert routing.where("ca_work", "t4")["at"] == [acme] and routing.where("ca_work", "t4")["why"] == "Your Acme quote"
    assert "Acme growth" not in subjects(acme) and "Acme growth" in subjects("zero")
    assert "Your Acme quote" in subjects(acme) and "Cinoche on Friday" in subjects(lambi)
    # the panels, from the same read
    rows = {r["subject"]: r for r in mail.inbox(acme)}
    assert mailprio.panel_of(rows["Your Acme quote"], mailprio.sorted_(acme))[0] == "urgent_important"


def test_a_conversation_is_read_again_when_a_message_comes_or_urgency_goes_stale(shared, monkeypatch):
    fake(monkeypatch, lambda s, b: {"panel": "urgent"} if "Cinoche" in s else {})
    mailread.read("ca_work")
    ms = mail.held("ca_work")["conversations"]["t1"]
    x = mailread.verdict("ca_work", "t1")
    now = datetime.now().astimezone()
    assert not mailread.due(ms, x, now)
    assert mailread.due(ms + [{**ms[-1], "date": (now + timedelta(minutes=1)).isoformat()}], x, now)
    assert mailread.due(ms, {**x, "at": "2000-01-01T00:00:00+00:00"}, now)
    assert not mailread.due(ms, {**x, "by": "you", "at": "2000-01-01T00:00:00+00:00"}, now)  # the owner's word holds


def test_a_left_out_conversation_waits_and_the_owners_fix_is_a_lesson(shared, monkeypatch):
    acme, lambi = shared["acme"], shared["lambi"]
    fake(monkeypatch, lambda s, b: {"workspaces": [lambi]} if "Cinoche" in s else None)
    assert mailread.read("ca_work") == 1
    routing.place("ca_work")
    assert "Cinoche on Friday" in subjects(lambi)
    got = routing.fix("ca_work", "t1", [acme])
    assert got["by"] == "you" and got["at"] == [acme]
    assert mailread.verdict("ca_work", "t1")["by"] == "you"
    assert mailread.lessons() == ["Mail like “Cinoche on Friday” from Guillaume <guillaume@x.org> goes to Acme, not Lambi."]
    seen = fake(monkeypatch, lambda s, b: {})
    mailread.read("ca_work")
    assert "goes to Acme, not Lambi" in seen[0]["manifest"] and "Cinoche" not in seen[0]["items"]  # read, not re-read


def test_the_owners_move_to_another_panel_is_kept_and_a_lesson(shared, monkeypatch):
    fake(monkeypatch, lambda s, b: {"panel": "info"})
    mailread.read("ca_work")
    ck = next(r["key"] for r in mail.inbox("zero") if r["subject"] == "Acme growth")
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as c:
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "important"}, headers=agent).status_code == 403
        assert c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "nope"}, headers=H).status_code == 400
        assert c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "important"}, headers=H).json()["panel"] == "important"
        c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "important", "text": " Josh  is a partner "}, headers=H)
        got = c.get("/api/ws/zero/mail?panel=important").json()
        assert [x["key"] for x in got["conversations"]] == [ck]
        assert c.get(f"/api/ws/zero/mail/{ck}").json()["prio"]["by"] == "you"
    assert mailread.lessons() == ["Mail like “Acme growth” from Josh is Important, not Information: Josh is a partner"]

    class Done:
        compacted = ["Josh is a partner: important.", " "]
    monkeypatch.setattr(mailread, "LESSONS", 0)
    monkeypatch.setattr("swim.steps.run", lambda step, ws, model, **kw: Done)
    assert mailread.compact()
    assert mailread.lessons() == ["Josh is a partner: important."]


def test_the_solicitation_policy_reads_the_same_verdicts(shared, monkeypatch):
    fake(monkeypatch, lambda s, b: {"kind": "cold", "sure": 0.97, "why": "Growth pitch"} if "growth" in s
         else {"kind": "lead", "sure": 0.6} if "quote" in s else {})
    mailread.read("ca_work")
    by = solicit._strangers("ca_work", [m for ms in mail.held("ca_work")["conversations"].values() for m in ms], solicit.state())
    assert set(by) == {"josh@trygrowthcore.com", "ana@new.io"}  # Zoe's domain is known: no stranger
    got = solicit.judge("ca_work", by, {})
    assert got["josh@trygrowthcore.com"] == {"kind": "cold", "confidence": 0.97, "line": "", "why": "Growth pitch"}
    assert got["ana@new.io"]["kind"] == "lead"


def test_a_domain_is_taken_out_of_people_by_the_owner(shared):
    people.create({"name": "Zoe", "emails": ["zoe@x.org"]})
    assert "x.org" in people.known_domains() and "gmail.com" not in people.known_domains()
    pid = people.find("Guillaume")["people"][0]["id"]
    people.update(pid, {"emails": ["guillaume@x.org", "g@home.net"]})
    assert people.view(pid)["domains"] == [{"domain": "x.org", "people": 2}, {"domain": "home.net", "people": 1}]
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as c:
        assert [x["name"] for x in c.get("/api/people/domain/x.org").json()["people"]] == ["Guillaume", "Zoe"]
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert c.post("/api/people/domain/remove", json={"domain": "x.org"}, headers=agent).status_code == 403
        assert c.post("/api/people/domain/remove", json={"domain": "gmail.com"}, headers=H).status_code == 400
        got = c.post("/api/people/domain/remove", json={"domain": "@X.org"}, headers=H).json()
    assert got == {"domain": "x.org", "removed": ["Zoe"], "kept": ["Guillaume"]}
    assert people.get(pid)["emails"] == ["g@home.net"] and "x.org" not in people.known_domains()


def test_the_rules_zero_made_are_deleted_and_the_old_guesses_placed_again(shared, monkeypatch):
    acme = shared["acme"]
    mine = records.create(acme, "filter", {"title": "Mine", "conditions": [{"field": "from", "op": "is", "value": "ana@new.io"}]})
    records.create(acme, "filter", {"title": "Josh", "conditions": [{"field": "from", "op": "is", "value": "josh@trygrowthcore.com"}]}, by=mailrules.MAKER)
    assert mailrules.purge() == 1 and [r["id"] for r in records.find(acme, "filter")] == [mine["id"]]
    store.write_json(routing._path("ca_work"), {"placed": {"t3": {"to": [acme], "by": "step", "upto": NOW.isoformat()},
                                                           "t1": {"to": [acme], "by": "you", "upto": NOW.isoformat()}}})
    assert mailread.redo() == 1
    assert set(routing.load("ca_work")["placed"]) == {"t1"}
