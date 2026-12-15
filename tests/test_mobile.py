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
