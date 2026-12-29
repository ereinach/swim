"""Shared sign-ins (signins.py), the pilot's choice of a browser (pilot.py) and the server's own browser (headless.py)."""
import http.server
import json
import stat
import threading
import time

import pytest
from fastapi.testclient import TestClient

from swim import headless, health, permissions, pilot, signins, store

from test_records import home  # noqa: F401  (the fixture)

COOKIE = {"name": "sid", "value": "abc", "domain": ".venn.ca", "path": "/", "expires": -1, "httpOnly": True, "secure": True, "sameSite": "Lax"}


def test_a_site_is_named_by_what_its_sign_in_covers():
    assert signins.site("https://app.venn.ca/transactions?x=1") == "venn.ca"
    assert signins.site("venn.ca") == "venn.ca"
    assert signins.site("https://apps.cra-arc.gc.ca/ebci/") == "cra-arc.gc.ca"
    assert signins.site("https://entreprises.gouv.qc.ca/") == "entreprises.gouv.qc.ca"
    assert signins.site("https://www.bbc.co.uk/news") == "bbc.co.uk"
    assert signins.site("http://127.0.0.1:8000/x") == "127.0.0.1"
    assert signins.site("") == "" and signins.site("about:blank") == ""
    assert signins.within(".app.venn.ca", "venn.ca") and not signins.within("notvenn.ca", "venn.ca")


def test_sharing_keeps_only_that_site_in_a_file_of_the_owners(home):
    assert signins.share("zero", "https://app.venn.ca/login")["site"] == "venn.ca"
    other = {**COOKIE, "domain": "tracker.example", "value": "no"}
    got = signins.put("zero", "venn.ca", [COOKIE, other], [{"origin": "https://app.venn.ca", "localStorage": [{"name": "t", "value": "1"}]},
                                                             {"origin": "https://tracker.example", "localStorage": [{"name": "x", "value": "y"}]}], "mac", "Chrome")
    assert got["rev"] == 1 and got["by"] == "mac" and got["held"] and "cookies" not in got
    kept = signins.load("zero", "venn.ca")
    assert [c["domain"] for c in kept["cookies"]] == [".venn.ca"] and [o["origin"] for o in kept["origins"]] == ["https://app.venn.ca"]
    path = store.state_dir("zero") / "runs" / "browser" / "venn.ca.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert signins.plan() == {"zero": {"venn.ca": {"rev": 1, "by": "mac"}}}
    # the same sign-in again, its end date moved: nothing changed
    assert signins.put("zero", "venn.ca", [{**COOKIE, "expires": 99}], [], "mac")["rev"] == 1
    assert signins.stop("zero", "venn.ca") and signins.listing("zero") == [] and not path.exists()


def test_linkedin_is_never_shared_and_an_unshared_site_takes_nothing(home):
    with pytest.raises(ValueError, match="LinkedIn"):
        signins.share("zero", "https://www.linkedin.com/feed/")
    with pytest.raises(ValueError, match="not shared"):
        signins.put("zero", "venn.ca", [COOKIE], [], "mac")


def test_what_the_servers_browser_changed_is_kept_and_a_sign_in_page_is_said(home):
    signins.share("zero", "venn.ca")
    signins.put("zero", "venn.ca", [COOKIE], [], "mac")
    state, _ = signins.for_browser("zero")
    assert state["cookies"] == [COOKIE]
    signins.took("zero", {"cookies": [{**COOKIE, "value": "rotated"}, {**COOKIE, "domain": "other.example"}], "origins": []})
    kept = signins.load("zero", "venn.ca")
    assert kept["rev"] == 2 and kept["by"] == "server" and [c["value"] for c in kept["cookies"]] == ["rotated"]
    signins.took("zero", {"cookies": [], "origins": []})  # it holds nothing of the site: the sign-in is not forgotten
    assert signins.load("zero", "venn.ca")["rev"] == 2
    signins.wanted("zero", "venn.ca")
    assert [p["name"] for p in health.problems("zero") if p["fix"] == "browser"] == ["venn.ca"]
    signins.put("zero", "venn.ca", [{**COOKIE, "value": "fresh"}], [], "mac")  # the owner signed in again on the Mac
    assert not signins.load("zero", "venn.ca")["wants"] and not [p for p in health.problems("zero") if p["fix"] == "browser"]


def test_the_routes_are_the_owners_and_the_desktop_apps_only(home, monkeypatch):
    from swim import server
    monkeypatch.setattr(headless, "ready", lambda: True)
    forgot = []
    monkeypatch.setattr(headless, "forget", forgot.append)
    c = TestClient(server.app, headers={"X-Swim": "1"})
    got = c.get("/api/ws/zero/signins", params={"url": "https://www.linkedin.com/"}).json()
    assert got["can"] and got["site"] == "linkedin.com" and "LinkedIn" in got["refused"]
    assert c.post("/api/ws/zero/signins", json={"url": "https://www.linkedin.com/"}).status_code == 400
    assert c.post("/api/ws/zero/signins", json={"url": "https://app.venn.ca/"}).json()["site"] == "venn.ca"
    assert c.post("/api/ws/zero/signins/venn.ca/state", json={"cookies": [COOKIE], "agent": "Chrome"}).json()["rev"] == 1
    assert forgot == ["zero"]
    assert c.get("/api/signins/plan").json() == {"plan": {"zero": {"venn.ca": {"rev": 1, "by": "mac"}}}}
    assert c.get("/api/ws/zero/signins/venn.ca/state").json()["cookies"] == [COOKIE]
    t = store.create_thread("zero", "Read the bank")
    badge = {"X-Swim-Agent": permissions.badge("zero", t["id"])}
    for call in (lambda: c.get("/api/ws/zero/signins", headers=badge), lambda: c.get("/api/ws/zero/signins/venn.ca/state", headers=badge),
                 lambda: c.get("/api/signins/plan", headers=badge), lambda: c.post("/api/ws/zero/signins", json={"url": "https://x.example"}, headers=badge)):
        assert call().status_code == 403
    assert c.delete("/api/ws/zero/signins/venn.ca").json() == {"ok": True}
    assert c.get("/api/ws/zero/signins/venn.ca/state").status_code == 404


def test_with_the_window_closed_the_pilot_acts_in_the_servers_browser(home, monkeypatch):
    monkeypatch.setattr(pilot, "_seen", 0.0)
    monkeypatch.setattr(headless, "ready", lambda: True)
    monkeypatch.setattr(headless, "ask", lambda wid, cmd: {"url": "https://venn.ca", "where": "server", "asked": cmd["do"], "wid": wid})
    assert pilot.act("zero", {"do": "read"}) == {"url": "https://venn.ca", "where": "server", "asked": "read", "wid": "zero"}

    def fails(wid, cmd):
        raise RuntimeError("The server's browser is not ready")
    monkeypatch.setattr(headless, "ask", fails)
    with pytest.raises(pilot.Away, match="not ready"):
        pilot.act("zero", {"do": "read"})
    monkeypatch.setattr(headless, "ready", lambda: False)
    with pytest.raises(pilot.Away, match="no browser of its own"):
        pilot.act("zero", {"do": "read"})


# ------------------------------------------------------------------ the real browser, where it is installed

PAGES = {
    "/": "<title>Bank</title><h1>Bank</h1><a href='/account'>My account</a>",
    "/login": "<title>Sign in</title><form><input name='user' aria-label='User'><input type='password' aria-label='Password'><button>Sign in</button></form>",
    "/form": "<title>Form</title><form action='/sent'><input name='amount' aria-label='Amount'><button type='button' onclick=\"document.title='Checked'\">Check</button><button>Submit</button></form>",
    "/sent": "<title>Sent</title><p>Sent.</p>",
}


class _Bank(http.server.BaseHTTPRequestHandler):
    """A site with a sign-in: /account shows the balance to who holds the cookie, and replaces the cookie at each visit."""

    def do_GET(self):
        path, cookie = self.path.split("?")[0], self.headers.get("Cookie", "")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        if path == "/account":
            if "sid=" in cookie:
                self.send_header("Set-Cookie", "sid=rotated; Path=/")
                body = "<title>Account</title><p>Balance: 1,234.56</p><script>localStorage.setItem('seen', 'yes'); console.error('a bank error')</script>"
            else:
                body = PAGES["/login"]
        else:
            body = PAGES.get(path, "<title>Nothing</title>")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def bank():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Bank)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def _browser(home):
    """The server's browser, or the test is skipped where it is not installed."""
    if not headless.ready():
        pytest.skip("Playwright is not installed")
    try:
        return headless.ask("zero", {"do": "open", "url": "about:blank"})
    except RuntimeError as why:
        pytest.skip(str(why))


@pytest.mark.browser
def test_the_servers_browser_reads_signed_in_and_gives_back_what_changed(home, bank):
    _browser(home)
    # not shared: the bank asks to sign in, and nothing is said above the workspace (it is not a shared site)
    got = headless.ask("zero", {"do": "open", "url": bank + "/account"})
    assert got["where"] == "server" and got["title"] == "Sign in" and "signin" in got
    assert any(p["kind"] == "password" for p in got["parts"]) and not signins.problems("zero")
    assert "owner types passwords" in headless.ask("zero", {"do": "fill", "ref": next(p["ref"] for p in got["parts"] if p["kind"] == "password"), "text": "x"})["error"]
    # shared, with the Mac's sign-in: the same address now shows the account
    signins.share("zero", bank)
    signins.put("zero", "127.0.0.1", [{"name": "sid", "value": "from-mac", "domain": "127.0.0.1", "path": "/", "expires": -1,
                                       "httpOnly": False, "secure": False, "sameSite": "Lax"}], [], "mac", "Mozilla/5.0 TestMac")
    headless.forget("zero")
    got = headless.ask("zero", {"do": "open", "url": bank + "/account"})
    assert "Balance: 1,234.56" in got["text"] and "signin" not in got
    assert got["errors"] and "a bank error" in got["errors"][0]["message"]
    # what the bank replaced, and what its page kept, are the server's news for the Mac
    kept = signins.load("zero", "127.0.0.1")
    assert kept["by"] == "server" and kept["rev"] == 2 and [c["value"] for c in kept["cookies"]] == ["rotated"]
    assert kept["origins"][0]["localStorage"] == [{"name": "seen", "value": "yes"}]
    # a final click is not done until the owner says so; another is
    got = headless.ask("zero", {"do": "open", "url": bank + "/form"})
    ref = {p["label"]: p["ref"] for p in got["parts"]}
    assert headless.ask("zero", {"do": "fill", "ref": ref["Amount"], "text": "12.50"})["parts"][0]["value"] == "12.50"
    assert headless.ask("zero", {"do": "click", "ref": ref["Check"]})["title"] == "Checked"
    held = headless.ask("zero", {"do": "click", "ref": ref["Submit"]})
    assert held["final"] == 'Click "Submit"' and headless.ask("zero", {"do": "read"})["title"] == "Checked"
    assert headless.ask("zero", {"do": "click", "ref": ref["Submit"], "sure": True})["title"] == "Sent"
    shot = headless.ask("zero", {"do": "shot"})
    assert open(shot["path"], "rb").read(4) == b"\x89PNG"
    # the session ends on the bank's side: the sign-in page is said, on the lock and above the workspace
    signins.put("zero", "127.0.0.1", [{"name": "old", "value": "x", "domain": "127.0.0.1", "path": "/elsewhere", "expires": -1,
                                       "httpOnly": False, "secure": False, "sameSite": "Lax"}], [], "mac")
    headless.forget("zero")
    assert "signin" in headless.ask("zero", {"do": "open", "url": bank + "/account"})
    assert signins.problems("zero")[0]["name"] == "127.0.0.1"
    headless.forget("zero")


def test_the_plan_reads_the_sign_ins_once_until_one_changes(home, monkeypatch):
    """The desktop app asks for the plan every minute: the shared sites' files (their cookies) are read once, and again
    only when one of them changed."""
    monkeypatch.setattr(store, "RACY", 0)
    signins.share("zero", "https://app.venn.ca/login")
    signins.put("zero", "venn.ca", [COOKIE], [], "mac")
    read = []
    real = store.read_json
    monkeypatch.setattr(store, "read_json", lambda p, d=None: (read.append(p.name) if p.parent.name == "browser" else None) or real(p, d))
    assert signins.plan() == {"zero": {"venn.ca": {"rev": 1, "by": "mac"}}} and read == ["venn.ca.json"]
    assert signins.plan() == {"zero": {"venn.ca": {"rev": 1, "by": "mac"}}} and read == ["venn.ca.json"]  # kept
    signins.put("zero", "venn.ca", [{**COOKIE, "value": "new"}], [], "server")
    read.clear()
    assert signins.plan() == {"zero": {"venn.ca": {"rev": 2, "by": "server"}}} and "venn.ca.json" in read
