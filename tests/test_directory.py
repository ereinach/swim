"""The directory, a person's mail, what we know and the threads people came up in. Composio and the model are faked."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import composio, directory, people, portrait, records, settings, store
from test_history import H, _calls, claude, home  # noqa: F401  the fake Claude Code and its home

NOW = datetime.now().astimezone().replace(microsecond=0)


def gm(mid, to, subject, days=1, thread=None, sender="Me <me@work.com>"):
    return {"messageId": mid, "threadId": thread or f"t{mid}", "sender": sender, "to": to, "subject": subject,
            "labelIds": ["SENT"], "messageTimestamp": (NOW - timedelta(days=days)).isoformat()}


SENT = [
    gm("1", "Ada Lovelace <ada@client.com>", "Your trial of Paloma"),
    gm("2", "ada@client.com", "Re: Your trial of Paloma", thread="t1"),
    gm("3", "jean.dupont@acme.fr, Me <me@work.com>", "Pricing"),
    gm("4", "Bob <bob@x.org>", "Lunch?", days=300),
]
FROM_ADA = [gm("9", "Me <me@work.com>", "Question about the trial", days=0.5, thread="t9", sender="Ada Lovelace <ada@client.com>")]


@pytest.fixture
def box(home, monkeypatch):
    """A Gmail account ticked in a workspace, and Composio answering with SENT and FROM_ADA."""
    calls = []

    def call(method, path, body=None, query=None):
        args = (body or {}).get("arguments", {})
        calls.append(args)
        assert path.endswith("/GMAIL_FETCH_EMAILS") and args["verbose"] is False
        if args["query"].startswith("in:sent"):
            return {"successful": True, "data": {"messages": SENT}}
        if args["query"].startswith("from:ada@client.com"):
            return {"successful": True, "data": {"messages": FROM_ADA}}
        return {"successful": True, "data": {"messages": []}}
    monkeypatch.setattr(composio, "_call", call)
    settings.set_key("COMPOSIO_API_KEY", "ak_test")
    store.write_json(composio._path(), {"user": "owner", "accounts": [
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE"}]})
    ws = store.add_workspace(home / "paloma", "Paloma")
    store.update_workspace(ws["id"], {"accounts": ["ca_work"]})
    return calls


def test_the_directory_holds_who_the_owner_wrote_to(box):
    assert directory.sync("ca_work", "gmail", NOW) == 4  # NOW, not the clock: the module is loaded minutes before the test runs
    since = int(box[0]["query"].split("after:")[1])
    assert abs(since - (NOW - timedelta(days=730)).timestamp()) < 2  # two years back, the first time
    got = directory.suggest("paloma")
    assert [(m["name"], m["address"], m["conversations"]) for m in got["mail"]] == [
        ("Ada Lovelace", "ada@client.com", 1), ("Jean Dupont", "jean.dupont@acme.fr", 1), ("Bob", "bob@x.org", 1)]
    assert [m["address"] for m in directory.suggest("paloma", "dupont")["mail"]] == ["jean.dupont@acme.fr"]
    assert directory.suggest("paloma", "acme")["mail"][0]["name"] == "Jean Dupont"  # the address's domain matches too

    # the next read starts where the last one stopped
    directory.sync("ca_work", "gmail")
    assert int(box[-1]["query"].split("after:")[1]) > NOW.timestamp() - 7200

    # someone in People leaves the mail list; someone of the address book shows when searched for
    people.create({"name": "Ada Lovelace", "emails": ["ada@client.com"]})
    people.create({"name": "Bob Martin", "emails": ["bob@x.org"], "company": "X"})
    got = directory.suggest("paloma", "bob")
    assert got["mail"] == [] and [p["name"] for p in got["people"]] == ["Bob Martin"]
    assert directory.suggest("zero", "bob")["people"] == []  # in Zero everyone is already there


def test_a_workspace_without_people_or_mailboxes_reads_nothing(box):
    store.update_workspace("paloma", {"people": False})
    assert directory.start("paloma") == 0 and box == []
    assert directory.suggest("zero")["mail"] == []  # Zero ticks no mailbox


def test_a_person_page_holds_their_mail_what_is_coming_and_what_we_know(box, claude):
    from swim.server import app
    c = TestClient(app)
    directory.sync("ca_work", "gmail")
    ada = c.post("/api/people", json={"name": "Ada Lovelace", "emails": ["ada@client.com"], "workspaces": ["paloma"]}, headers=H).json()
    assert directory.received(ada["id"]) == 1
    task = records.create("paloma", "task", {"title": "Follow up with Ada", "due": "2026-12-01", "people": [ada["id"]]})
    records.create("paloma", "task", {"title": "Done already", "status": "done", "people": [ada["id"]]})
    with pytest.raises(records.Refused):
        records.create("paloma", "task", {"title": "Nobody", "people": ["p-00000000"]})

    page = c.get(f"/api/people/{ada['id']}").json()
    assert [(m["subject"], m["sent"], m["received"]) for m in page["mail"]] == [
        ("Question about the trial", 0, 1), ("Your trial of Paloma", 2, 0)]
    assert [(u["type"], u["title"], u["when"]) for u in page["upcoming"]] == [("task", "Follow up with Ada", "2026-12-01")]
    assert page["upcoming"][0]["id"] == task["id"]

    (claude / "answer").write_text("<lines>\n<item>\nTrying Paloma; asked a question about the trial.\n</item>\n</lines>\n")
    assert portrait.write(ada["id"]) == ["Trying Paloma; asked a question about the trial."]
    [call] = _calls(claude)
    assert "email: Your trial of Paloma (2 from the owner, 0 from them)" in call["stdin"]
    assert portrait.write(ada["id"]) is None and len(_calls(claude)) == 1  # nothing new: no call
    assert c.get(f"/api/people/{ada['id']}").json()["known"]["lines"] == ["Trying Paloma; asked a question about the trial."]


def test_someone_known_is_linked_with_a_click(box):
    from swim.server import app
    p = people.create({"name": "Bob Martin"})
    got = TestClient(app).patch(f"/api/people/{p['id']}", json={"link": "paloma"}, headers=H).json()
    assert got["workspaces"] == ["paloma"]


def test_a_thread_leaves_a_line_in_the_timeline_of_the_people_it_was_about(home, claude):
    ws = store.add_workspace(home / "paloma", "Paloma")
    store.update_workspace(ws["id"], {"people": True})  # People is off until ticked
    ada = people.create({"name": "Ada Lovelace", "workspaces": [ws["id"]]})
    people.create({"name": "Someone Else", "workspaces": [ws["id"]]})
    assert portrait.mentions(ws["id"], "t1", "We talked about the weather.") == 0 and _calls(claude) == []  # nobody named: no call

    (claude / "answer").write_text(f"<about>\n<item>\n<person>\n{ada['id']}\n</person>\n<line>\nAgreed to send Ada the pricing.\n</line>\n</item>\n"
                                   f"<item>\n<person>\np-ffffffff\n</person>\n<line>\nNobody.\n</line>\n</item>\n</about>\n")
    assert portrait.mentions(ws["id"], "t1", "[You]\nFollow up with Ada Lovelace about pricing.") == 1
    assert "Ada Lovelace" in _calls(claude)[0]["stdin"] and "Someone Else" not in _calls(claude)[0]["stdin"]
    [i] = people.view(ada["id"])["interactions"]
    assert (i["summary"], i["channel"], i["thread"], i["workspace"]) == ("Agreed to send Ada the pricing.", "thread", "t1", ws["id"])

    # written again, the thread's line replaces the old one
    portrait.mentions(ws["id"], "t1", "[You]\nFollow up with Ada Lovelace about pricing.")
    assert len(people.view(ada["id"])["interactions"]) == 1
