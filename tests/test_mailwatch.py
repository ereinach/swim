"""The mail watch: a cheap look per mailbox, a fetch only when mail came. Composio is faked (test_mail's box)."""
from datetime import datetime, timedelta

from swim import composio, dashboard, mail, mailboxes, mailwatch, store
from test_mail import box  # noqa: F401  (the fixture)
from test_swim import home  # noqa: F401


def history(answers):
    """Composio's proxy answering Gmail's profile and history with `answers` (a list, one per history call), the rest
    as the box does. Returns the endpoints asked."""
    asked, inner = [], composio._call

    def call(method, path, body=None, query=None):
        if path.endswith("/proxy"):
            url = body["endpoint"]
            asked.append(url)
            if url.endswith("/profile"):
                return {"status": 200, "data": {"historyId": "100"}}
            return answers.pop(0)
        return inner(method, path, body, query)
    composio._call = call
    return asked


def test_gmail_changed_reads_its_history(box, monkeypatch):
    asked = history([
        {"status": 200, "data": {"historyId": "120", "history": [
            {"messagesAdded": [{"message": {"id": "d1", "labelIds": ["DRAFT"]}}]},  # a draft being typed: no mail
            {"labelsRemoved": [{"message": {"id": "m1"}, "labelIds": ["UNREAD"]}]},
            {"labelsRemoved": [{"message": {"id": "m2"}, "labelIds": ["INBOX"]}]}]}},
        {"status": 200, "data": {"historyId": "130", "history": [{"messagesAdded": [{"message": {"id": "n", "labelIds": ["INBOX", "UNREAD"]}}]}]}},
        {"status": 404, "data": {"error": {"message": "not found"}}},
        {"status": 500, "data": {}}])
    Gmail = mailboxes.Gmail
    assert Gmail.changed("ca_work", {}) == (True, {"history": "100"})  # no state: yes, and where it stands
    assert Gmail.changed("ca_work", {"history": "100"}) == (False, {"history": "120", "moves": {"m1": {"read": True}, "m2": {"archived": True}}})
    assert Gmail.changed("ca_work", {"history": "120"}) == (True, {"history": "130"})
    assert Gmail.changed("ca_work", {"history": "1"}) == (True, {"history": "100"})  # too old for Gmail: start again
    assert "startHistoryId=120" in asked[2]
    try:
        Gmail.changed("ca_work", {"history": "130"})
        raise AssertionError("a refusal is said")
    except mailboxes.Error:
        pass


def test_outlook_changed_compares_its_inbox_counts(monkeypatch):
    counts = [{"totalItemCount": 5, "unreadItemCount": 2}, {"totalItemCount": 5, "unreadItemCount": 2}, {"totalItemCount": 6, "unreadItemCount": 3}]
    monkeypatch.setattr(mailboxes, "_peek", lambda acc, url: (200, counts.pop(0)))
    state = {}
    seen = []
    for _ in range(3):
        came, state = mailboxes.Outlook.changed("ca_o", state)
        seen.append(came)
    assert seen == [True, False, True]


def test_a_look_fetches_only_when_mail_came_and_applies_moves_without_one(box, monkeypatch):
    mail.sync("zero")
    m1 = next(m for m in mail._account("ca_work")["messages"].values() if m["id"] == "1")
    assert not m1.get("archived")
    fetches = []
    real = mail.fetch
    monkeypatch.setattr(mail, "fetch", lambda *a, **k: fetches.append(k) or real(*a, **k))
    mailwatch._STATE.clear()
    history([{"status": 200, "data": {"historyId": "110"}},
             {"status": 200, "data": {"historyId": "111", "history": [{"labelsRemoved": [{"message": {"id": "1"}, "labelIds": ["INBOX"]}]}]}},
             {"status": 200, "data": {"historyId": "112", "history": [{"labelsRemoved": [{"message": {"id": "1"}, "labelIds": ["INBOX"]}]}]}},
             {"status": 200, "data": {"historyId": "113", "history": [{"messagesAdded": [{"message": {"id": "9", "labelIds": ["INBOX"]}}]}]}}])
    assert mailwatch.look("ca_work", "gmail") == "fetched"  # the first look after a start says yes once
    assert fetches[-1] == {"margin": mailwatch.MARGIN, "reads": False}
    assert mailwatch.look("ca_work", "gmail") == "same"  # nothing in the history
    stat = mail._path("ca_work").stat().st_mtime_ns
    assert mailwatch.look("ca_work", "gmail") == "moved"  # archived in Gmail: archived here, no fetch
    assert mail._account("ca_work")["messages"][m1["key"]]["archived"] is True and len(fetches) == 1
    stat = mail._path("ca_work").stat().st_mtime_ns
    assert mailwatch.look("ca_work", "gmail") == "same"  # the same again (Swim's own archive, echoed): nothing written
    assert mail._path("ca_work").stat().st_mtime_ns == stat
    assert mailwatch.look("ca_work", "gmail") == "fetched" and len(fetches) == 2
    assert mailwatch._STATE["ca_work"]["svc"] == {"history": "113"}


def test_a_failed_look_waits_longer_and_keeps_its_state(box, monkeypatch):
    mail.sync("zero")
    mailwatch._STATE.clear()
    mailwatch._STATE["ca_work"] = {"svc": {"history": "50"}, "next": 0.0, "fails": 0}

    def down(acc, state):
        raise composio.Offline("no network")
    monkeypatch.setattr(mailboxes.Gmail, "changed", staticmethod(down))
    assert mailwatch.look("ca_work", "gmail") == "failed"
    assert mailwatch._STATE["ca_work"] == {"svc": {"history": "50"}, "next": 0.0, "fails": 1}
    assert [mailwatch.every(0, n) for n in range(6)] == [60, 120, 240, 480, 900, 900]


def test_how_often_follows_the_owner(home):
    assert mailwatch.every(30) == mailwatch.FAST
    assert mailwatch.every(mailwatch.AWAY + 1) == mailwatch.SLOW
    assert mailwatch.every(mailwatch.GONE) is None
    assert mailwatch.away() == float("inf")  # never seen
    now = datetime.now().astimezone()
    dashboard.seen("zero", now - timedelta(minutes=3))
    assert 60 <= mailwatch.away(now) <= 180 + 60


def test_tick_watches_held_accounts_only_and_one_at_a_time(box, monkeypatch):
    mailwatch._STATE.clear()
    assert mailwatch.tick(gone=0) == []  # never fetched: the first fetch is mail.routine's
    mail.sync("zero")
    looked = []
    monkeypatch.setattr(mailwatch, "look", lambda acc, app: looked.append(acc))
    assert mailwatch.tick(mono=0, gone=0) == ["ca_work"]
    import time
    for _ in range(50):
        if not mailwatch._BUSY:
            break
        time.sleep(0.01)
    assert looked == ["ca_work"]
    assert mailwatch.tick(gone=0) == []  # not due again before FAST seconds
    assert mailwatch.tick(mono=10**9, gone=mailwatch.GONE) == []  # the owner away: no look
    store.update_workspace("zero", {"accounts": []})
    assert mailwatch.tick(mono=10**9, gone=0) == []
