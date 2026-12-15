"""Mail by priority (mailprio.py): Zero sorts the recent mail into the Inbox's panels, reading the goals and the
backlog, and learns from the owner's moves. The model is faked."""
from datetime import datetime

from fastapi.testclient import TestClient

from swim import mail, mailprio, permissions, records
from test_mail import box  # noqa: F401  (the fixture: a Gmail account ticked in Zero)
from test_swim import H, home  # noqa: F401


def _fake(monkeypatch, panels):
    """The step: each conversation by its subject -> panel; what it read kept."""
    seen = []

    def judge(ws, context, lessons, items):
        seen.append({"context": context, "lessons": lessons, "items": items})
        out = []
        for block in items.split("\n\n"):
            n, rest = block[1:].split("] ", 1)
            subject = rest.split('"')[1]
            if subject in panels:
                out.append({"id": n, "cat": panels[subject], "why": f"because {subject}"})
        return out + [{"id": "99", "cat": "urgent", "why": "made up"}, {"id": "0", "cat": "casino", "why": "?"}]
    monkeypatch.setattr(mailprio, "judge", judge)
    return seen


def test_it_sorts_the_recent_mail_with_the_goals_and_the_backlog(box, monkeypatch):
    mail.sync("zero")
    records.create("zero", "task", {"title": "Sign the Acme contract", "due": "2026-12-20"})
    seen = _fake(monkeypatch, {"Contract": "urgent_important", "Re: our call": "delegate"})
    assert mailprio.check("zero") == 2  # a made-up id or panel is dropped
    assert "Sign the Acme contract (due 2026-12-20)" in seen[0]["context"] and "goals this week" in seen[0]["context"]
    assert "shows because" in seen[0]["items"]
    rows = {r["subject"]: r for r in mail.inbox("zero")}
    items = mailprio.sorted_("zero")
    assert mailprio.panel_of(rows["Contract"], items) == ("urgent_important", "because Contract")
    assert mailprio.check("zero") == 0 or len(seen) == 2  # what is sorted is not sorted again, but what the step left out

    mail._ROWS.clear()
    assert mail.unread_count("zero") == sum(1 for s in ("Contract", "Re: our call") if rows[s]["unread"])


def test_an_urgent_one_is_sorted_again_once_stale(box, monkeypatch):
    mail.sync("zero")
    _fake(monkeypatch, {"Contract": "urgent"})
    mailprio.check("zero")
    r = next(r for r in mail.inbox("zero") if r["subject"] == "Contract")
    items = mailprio.sorted_("zero")
    now = datetime.now().astimezone()
    assert not mailprio.due(r, items, now)
    items[r["key"]]["at"] = "2000-01-01T00:00:00+00:00"
    assert mailprio.due(r, items, now)
    assert mailprio.due({**r, "count": r["count"] + 1}, items, now)  # a new message: sorted again


def test_the_owners_move_is_kept_and_teaches(box, monkeypatch):
    mail.sync("zero")
    _fake(monkeypatch, {"Contract": "info"})
    mailprio.check("zero")
    ck = next(r["key"] for r in mail.inbox("zero") if r["subject"] == "Contract")
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as c:
        agent = {**H, "X-Swim-Agent": permissions.badge("zero", "t1")}
        assert c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "important"}, headers=agent).status_code == 403
        assert c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "nope"}, headers=H).status_code == 400
        assert c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "important", "text": " Ada is  a client "}, headers=H).json()["panel"] == "important"
        got = c.get("/api/ws/zero/mail?panel=important").json()
        assert [x["key"] for x in got["conversations"]] == [ck] and got["panels"]["important"]["count"] == 1
        assert c.get(f"/api/ws/zero/mail/{ck}").json()["prio"]["by"] == "you"
    assert "moved from info to important: Ada is a client" in mailprio.teaching("zero")
    with TestClient(__import__("swim.server", fromlist=["app"]).app) as c:  # the why, written after the move
        c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "delegate"}, headers=H)
        c.post(f"/api/ws/zero/mail/{ck}/prio", json={"panel": "delegate", "text": "her assistant handles it"}, headers=H)
    assert "moved from important to delegate: her assistant handles it" in mailprio.teaching("zero")
    assert len(mailprio.load("zero")["notes"]) == 2
    _fake(monkeypatch, {"Contract": "info"})
    r = next(r for r in mail.inbox("zero") if r["key"] == ck)
    assert not mailprio.due(r, mailprio.sorted_("zero"), datetime.now().astimezone())  # the step never undoes it

    class Done:
        compacted = ["Ada's mail is important.", " "]
    monkeypatch.setattr("swim.steps.run", lambda step, ws, model, **kw: Done)
    assert mailprio.compact("zero")
    assert mailprio.teaching("zero") == "- Ada's mail is important."
