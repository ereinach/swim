"""Verification codes (codes.py): found by a pattern match, shown 10 minutes from any mailbox, never to an agent."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import codes, permissions, store
from test_swim import home  # noqa: F401  (the fixture)

NOW = datetime.now().astimezone().replace(microsecond=0)


def mail(subject, snippet="", body="", sender=("GitHub", "noreply@github.com"), ago=1, **more):
    return {"key": f"k-{subject}-{snippet}"[:60], "id": "m", "account": "ca_1", "subject": subject, "snippet": snippet,
            "body": body, "from": {"name": sender[0], "address": sender[1]},
            "date": (NOW - timedelta(minutes=ago)).isoformat(), **more}


@pytest.fixture(autouse=True)
def clean():
    codes._codes.clear()
    codes._gone.clear()
    yield
    codes._codes.clear()
    codes._gone.clear()


@pytest.mark.parametrize("m, code", [
    (mail("[GitHub] Please verify your device", "Verification code: 481922. If you did not try to sign in…"), "481922"),
    (mail("123456 is your Instagram code", "Someone tried to log in"), "123456"),
    (mail("Votre code de sécurité", "Votre code de sécurité est 48 19 22. Il expire dans 10 minutes."), "48 19 22"),
    (mail("Sign in to Acme", "Your one-time passcode is 532-118"), "532-118"),
    (mail("Slack confirmation code: K7Q-2MX", "Confirm your email address"), "K7Q-2MX"),
    (mail("Your login code", "© 2026 Acme Inc. Your code is 7712. It expires soon."), "7712"),
])
def test_codes_are_found(m, code):
    assert codes.find(m) == code


@pytest.mark.parametrize("m", [
    mail("Order 48192233 confirmed", "Thanks for your order. Total: $123.45"),  # no code word near a number
    mail("20% off: use promo code SAVE2026", "Your discount code is SAVE20"),  # selling something
    mail("Your weekly digest", "Your verification code tips: 123456", list="<news.acme.com>"),  # a mailing list
    mail("Your code expires in 2026", "Verify your code before 2026"),  # a year is no code
    mail("Your payment", "Verification of the payment code: 1500 € charged"),  # an amount
    mail("Lunch tomorrow?", "Shall we meet at 12:30, the code of the door is in my next mail"),  # no number
])
def test_what_is_no_code_is_left_alone(m):
    assert codes.find(m) == ""


def test_a_code_shows_with_its_sender_then_goes():
    assert codes.take([mail("[GitHub] Please verify your device", "Verification code: 481 922")], NOW) == 1
    c, = codes.due(NOW)
    assert (c["code"], c["copy"], c["service"], c["domain"], c["address"], c["to"]) == \
           ("481 922", "481922", "GitHub", "github.com", "noreply@github.com", "ca_1")
    assert 500 < c["left"] <= 540
    assert codes.take([mail("[GitHub] Please verify your device", "Verification code: 481 922")], NOW) == 0  # once
    assert codes.due(NOW + timedelta(minutes=10)) == []  # 10 minutes after its mail came
    assert codes._codes == {}  # and out of memory


def test_an_old_mail_is_no_code_and_a_dismissed_one_never_comes_back():
    assert codes.take([mail("Your login code", "Your code is 551234", ago=30)], NOW) == 0
    m = mail("Sign in", "Your code is 902211", sender=("BNC Sécurité", "alerte@secure.bnc.ca"))
    codes.take([m], NOW)
    c, = codes.due(NOW)
    assert (c["service"], c["domain"]) == ("BNC Sécurité", "bnc.ca") and codes._domain("x@mail.hsbc.co.uk") == "hsbc.co.uk"
    codes.gone(c["id"])
    assert codes.take([m], NOW) == 0 and codes.due(NOW) == []


def test_every_mailbox_is_looked_at_from_any_workspace(home, monkeypatch):  # noqa: F811
    from swim import mail as mailmod
    monkeypatch.setattr(codes, "_accounts", lambda: {"ca_zero": "gmail", "ca_proj": "outlook"})
    monkeypatch.setattr(mailmod, "_me", lambda acc: "me@x")
    got = {"gmail": [mail("Your Google verification code", "Your code is 640022")],
           "outlook": [mail("Ignore", "from me", sender=("Me", "me@x"))]}
    for app in got:
        monkeypatch.setattr(mailmod.SERVICES[app], "recent", lambda acc, since, most=10, app=app: [dict(m, id=app) for m in got[app]])
    assert codes.look(NOW) == 1
    assert [c["copy"] for c in codes.due(NOW)] == ["640022"]


def test_no_agent_reads_a_code(home):  # noqa: F811
    from swim.server import app
    codes.take([mail("123456 is your Instagram code", "Someone tried to log in")], NOW)
    c = TestClient(app)
    assert [x["copy"] for x in c.get("/api/codes").json()["codes"]] == ["123456"]
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    t = store.create_thread(wid, "Mine")
    for ws, tid in ((wid, t["id"]), ("zero", store.create_thread("zero", "Z")["id"])):
        badge = {"X-Swim": "1", "X-Swim-Agent": permissions.badge(ws, tid)}
        assert c.get("/api/codes", headers=badge).status_code == 403
        assert c.post("/api/codes/watch", headers=badge).status_code == 403
    assert c.post(f"/api/codes/{codes.due(NOW)[0]['id']}/gone", headers={"X-Swim": "1"}).json() == {"ok": True}
    assert c.get("/api/codes").json()["codes"] == []
