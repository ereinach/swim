"""Mail triaged from the list (mailbatch.py) and snoozed (mailsnooze.py). Composio is faked (test_mail's box)."""
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import composio, mail, mailsnooze, permissions
from test_mail import box  # noqa: F401  (the fixture)
from test_swim import H, home  # noqa: F401  (the fixture)


@pytest.fixture
def batch(box, monkeypatch):  # noqa: F811
    """The box, Gmail's batchModify answering too; the calls it got."""
    before, got = composio._call, []

    def call(method, path, body=None, query=None):
        if path.endswith("GMAIL_BATCH_MODIFY_MESSAGES"):
            got.append(body["arguments"])
            return {"successful": True, "data": {}}
        return before(method, path, body, query)
    monkeypatch.setattr(composio, "_call", call)
    mail.sync("zero")
    return got


def keys(*subjects, archived=False):
    rows = {r["subject"]: r["key"] for r in mail.inbox("zero", archived=archived, snoozed=True)}
    return [rows[s] for s in subjects]


def test_many_archived_in_one_call_per_account_and_undone(batch):
    ks = keys("Contract", "Your statement")
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as client:
        got = client.post("/api/ws/zero/mail/batch", json={"keys": ks, "do": "archive"}, headers=H).json()
        assert sorted(got["done"]) == sorted(ks) and got["failed"] == {}
        assert len(batch) == 1 and batch[0]["removeLabelIds"] == ["INBOX"] and len(batch[0]["messageIds"]) == 2
        assert not {"Contract", "Your statement"} & {r["subject"] for r in mail.inbox("zero")}
        client.post("/api/ws/zero/mail/batch", json={"keys": ks, "do": "unarchive"}, headers=H)  # Undo
        assert batch[-1]["addLabelIds"] == ["INBOX"]
        assert {"Contract", "Your statement"} <= {r["subject"] for r in mail.inbox("zero")}


def test_read_and_unread_from_the_list(batch):
    ks = keys("Contract", "50% off")
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as client:
        client.post("/api/ws/zero/mail/batch", json={"keys": ks, "do": "read"}, headers=H)
        assert batch[-1] == {"messageIds": batch[-1]["messageIds"], "removeLabelIds": ["UNREAD"]}
        assert not any(r["unread"] for r in mail.inbox("zero") if r["key"] in ks)
        client.post("/api/ws/zero/mail/batch", json={"keys": ks, "do": "unread"}, headers=H)
        assert batch[-1]["addLabelIds"] == ["UNREAD"] and len(batch[-1]["messageIds"]) == 2  # each one's last message
        assert all(r["unread"] for r in mail.inbox("zero") if r["key"] in ks)


def test_a_refused_account_changes_nothing_here(batch, monkeypatch):
    def no(*a, **k):
        raise mail.Error("refused")
    monkeypatch.setattr(mail.Gmail, "archive_many", staticmethod(no))
    ks = keys("Contract")
    got = mail_batch(ks, "archive")
    assert got["done"] == [] and got["failed"] == {ks[0]: "refused"}
    assert "Contract" in {r["subject"] for r in mail.inbox("zero")}


def mail_batch(ks, do, **kw):
    from swim import mailbatch
    return mailbatch.run("zero", ks, do, **kw)


def test_an_agent_is_refused(batch, home):  # noqa: F811
    badge = permissions.badge("zero", "t1")
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as client:
        r = client.post("/api/ws/zero/mail/batch", json={"keys": keys("Contract"), "do": "archive"}, headers={**H, "X-Swim-Agent": badge})
        assert r.status_code == 403 and batch == []


def test_snoozed_leaves_the_lists_and_comes_back_on_top(batch, monkeypatch):
    ck = keys("Card used")[0]  # the oldest
    soon = (datetime.now().astimezone() + timedelta(hours=2)).isoformat()
    mail_batch([ck], "snooze", until=soon)
    assert ck not in {r["key"] for r in mail.inbox("zero")}  # out of the lists, the rail's count and focus
    assert ck in {r["key"] for r in mail.inbox("zero", snoozed=True)}
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as client:
        got = client.get("/api/ws/zero/mail?panel=snoozed").json()
        assert [c["key"] for c in got["conversations"]] == [ck] and got["panels"]["snoozed"]["count"] == 1
        assert ck not in {c["key"] for c in client.get("/api/ws/zero/mail?panel=urgent_important").json()["conversations"]}
        later = time.time() + 3 * 3600  # its time comes: back, first, marked
        monkeypatch.setattr(mailsnooze.time, "time", lambda: later)
        rows = mail.inbox("zero")
        assert rows[0]["key"] == ck and rows[0]["snoozed"]["back"] == "time"
        first = client.get("/api/ws/zero/mail?panel=urgent_important").json()["conversations"]
        assert first[0]["key"] == ck and first[0]["attn"] == "you"  # in For you
        client.get(f"/api/ws/zero/mail/{ck}")  # opened: done
        assert mailsnooze.entries("zero") == {}


def test_a_new_message_brings_it_back_at_once(batch):
    ck = keys("Contract")[0]
    mail_batch([ck], "snooze", until=(datetime.now().astimezone() + timedelta(days=1)).isoformat())
    assert ck not in {r["key"] for r in mail.inbox("zero")}
    entry = dict(mailsnooze.entries("zero")[ck])
    mailsnooze._write("zero", lambda d: d.update({ck: {**entry, "last": "2000-01-01"}}))  # as if a message came since
    row = next(r for r in mail.inbox("zero") if r["key"] == ck)
    assert row["snoozed"]["back"] == "message"


def test_unsnooze_and_a_time_gone_is_refused(batch):
    ck = keys("Contract")[0]
    with pytest.raises(ValueError):
        mail_batch([ck], "snooze", until="2001-01-01T08:00:00+00:00")
    mail_batch([ck], "snooze", until=(datetime.now().astimezone() + timedelta(days=1)).isoformat())
    mail_batch([ck], "unsnooze")
    assert ck in {r["key"] for r in mail.inbox("zero")} and mailsnooze.entries("zero") == {}


def test_the_overlay_is_kept_between_refreshes(batch):
    ck = keys("Contract")[0]
    mail_batch([ck], "snooze", until=(datetime.now().astimezone() + timedelta(days=1)).isoformat())
    a, b = mail._made("zero"), mail._made("zero")
    assert a is b  # nothing made again while no snooze comes due


def test_many_moved_to_a_panel_with_one_lesson(batch, monkeypatch):
    from swim import mailprio, mailread
    said = []
    monkeypatch.setattr(mailread, "lesson", lambda text, then="": said.append(text))
    ks = keys("Contract", "50% off")
    assert sorted(mail_batch(ks, "move", panel="invoices")["done"]) == sorted(ks)
    assert {mailprio.sorted_("zero")[k]["cat"] for k in ks} == {"invoices"} and len(said) == 1
