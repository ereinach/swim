"""The phone app (/m, routes/mobile.py): its page, and every workspace's threads in one read."""
from fastapi.testclient import TestClient

from swim import permissions, store
from swim.routes.common import WEB
from test_swim import home  # noqa: F401  (the fixture)


def test_the_phone_page_is_served_with_its_shell(home):
    from swim.server import app
    c = TestClient(app)
    for path in ("/m", "/m/"):
        r = c.get(path)
        assert r.status_code == 200 and "/m/mobile.js" in r.text and 'rel="manifest"' in r.text
    for path in ("/m/mobile.js", "/m/mobile.css", "/m/manifest.json", "/m/sw.js", "/m/awake.js", "/m/icon-192.png"):
        assert c.get(path).status_code == 200, path
    assert c.get("/m/manifest.json").json()["start_url"] == "/m/"
    # every script the phone loads is one the web app has
    for src in __import__("re").findall(r'<script src="/([^"]+)"', (WEB / "m" / "index.html").read_text()):
        assert (WEB / src).is_file(), src


def test_every_workspace_threads_in_one_read(home, tmp_path):
    from swim.server import app
    folder = tmp_path / "lambi"
    folder.mkdir()
    ws = store.add_workspace(folder, "Lambi")
    a = store.create_thread("zero", "What moved today?")
    b = store.create_thread(ws["id"], "Publish the site")
    store.update_thread(ws["id"], b["id"], needs_you=True)
    gone = store.create_thread(ws["id"], "Old")
    store.update_thread(ws["id"], gone["id"], archived=True)
    d = TestClient(app).get("/api/mobile").json()
    assert [(w["id"], w["name"]) for w in d["workspaces"]] == [("zero", "Zero"), (ws["id"], "Lambi")]
    rows = {t["id"]: t for t in d["threads"]}
    assert set(rows) == {a["id"], b["id"]}  # not the archived one
    assert rows[b["id"]]["workspace"] == ws["id"] and rows[b["id"]]["needs_you"] is True
    assert rows[a["id"]]["workspace"] == "zero" and rows[a["id"]]["title"]
    assert [t["updated"] for t in d["threads"]] == sorted((t["updated"] for t in d["threads"]), reverse=True)
    assert "models" in d and "usage" in d


def test_an_agent_cannot_read_every_workspace_through_it(home):
    from swim.server import app
    t = store.create_thread("zero", "Hello")
    r = TestClient(app).get("/api/mobile", headers={"X-Swim-Agent": permissions.badge("zero", t["id"])})
    assert r.status_code == 403


def test_rows_are_kept_until_the_pulse_names_their_workspace(home, monkeypatch):
    from swim import pulse
    from swim.routes import mobile
    from swim.server import app
    c = TestClient(app)
    t = store.create_thread("zero", "Hello")
    c.get("/api/mobile")
    made = []
    rows = mobile._rows
    monkeypatch.setattr(mobile, "_rows", lambda wid: made.append(wid) or rows(wid))
    c.get("/api/mobile")
    assert made == []  # nothing announced: every workspace's rows as kept
    pulse.changed("elsewhere")
    c.get("/api/mobile")
    assert made == []
    store.update_thread("zero", t["id"], title="Hello again")  # its file written: the pulse names Zero
    d = c.get("/api/mobile").json()
    assert made == ["zero"] and next(r for r in d["threads"] if r["id"] == t["id"])["title"] == "Hello again"


def test_messages_gather_the_mail_that_matters_from_every_workspace(home, tmp_path, monkeypatch):
    """The Messages tab: every workspace's mail above Information, once each, newest first; words search every panel."""
    from swim import mail
    from swim.routes import mail as mail_routes
    from swim.server import app
    folder = tmp_path / "lambi"
    folder.mkdir()
    ws = store.add_workspace(folder, "Lambi")
    conv = lambda k, d, s: {"key": k, "app": "gmail", "from": "Ann", "subject": s, "snippet": "", "date": d, "count": 1, "unread": 1}
    rows = {"zero": [conv("a", "2026-12-20T10:00:00-05:00", "Invoice due"), conv("n", "2026-12-21T10:00:00-05:00", "Weekly news")],
            ws["id"]: [conv("b", "2026-12-22T10:00:00+01:00", "The site"), conv("a", "2026-12-20T10:00:00-05:00", "Invoice due")]}
    marks = {"a": ("urgent", "", ""), "n": ("info", "", ""), "b": ("important", "", ""), "u": ("other", "", ""), "o": ("other", "", "")}
    now = __import__("datetime").datetime.now().astimezone()
    rows["zero"] += [conv("u", now.isoformat(), "Just in"), conv("o", "2025-01-01T10:00:00+00:00", "Long ago")]
    monkeypatch.setattr(mail, "boxes", lambda w: {"x": "gmail"})
    monkeypatch.setattr(mail_routes, "_placed", lambda wid, archived, focused: (rows[wid], [marks[r["key"]] for r in rows[wid]], {}))
    c = TestClient(app)
    d = c.get("/api/mobile/mail").json()
    assert [(x["key"], x["workspace"]) for x in d["conversations"]] == [("u", "zero"), ("b", ws["id"]), ("a", "zero")]  # no newsletter nor old unsorted mail, "a" once
    assert [x["key"] for x in c.get("/api/mobile/mail", params={"q": "news"}).json()["conversations"]] == ["n"]
    assert [x["key"] for x in c.get("/api/mobile/mail", params={"ws": ws["id"]}).json()["conversations"]] == ["b", "a"]
    t = store.create_thread("zero", "Hello")
    assert c.get("/api/mobile/mail", headers={"X-Swim-Agent": permissions.badge("zero", t["id"])}).status_code == 403
