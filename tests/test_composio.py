"""Apps: the owner's accounts on outside services, through Composio. Composio itself is faked."""
import io
import json
import subprocess
import urllib.error
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from swim import agent, composio, settings, store
from test_swim import H, _wait_idle, fake_claude, home  # noqa: F401  (the fixtures)

KEY = "ak_test_1234567890"
MCP = "https://backend.composio.dev/tool_router/trs_1/mcp"
LISTING = {"items": [
    {"id": "ca_work", "toolkit": {"slug": "gmail"}, "alias": "work", "status": "ACTIVE",
     "state": {"authScheme": "OAUTH2", "val": {"displayName": "me@work.com", "oauth_token": "ya29.SECRET"}}},
    {"id": "ca_home", "toolkit": {"slug": "gmail"}, "alias": None, "status": "ACTIVE", "state": {"val": {"displayName": "me@home.com"}}},
    {"id": "ca_slack", "toolkit": {"slug": "slack"}, "status": "EXPIRED", "state": {"val": {}},
     "created_at": "2026-11-15T05:02:03.044Z", "status_reason": "Connection expired before authorization was started"},
    {"id": "ca_half", "toolkit": {"slug": "notion"}, "status": "INITIATED"},  # a sign-in never finished
], "next_cursor": None}


@pytest.fixture
def api(home, monkeypatch):
    """Composio, faked: the calls Swim makes to it, with canned answers. The key is saved."""
    made = []

    def call(method, path, body=None, query=None):
        composio._key()
        made.append((method, path, body or query))
        if path == "/connected_accounts":
            return LISTING
        if path == "/tool_router/session":
            return {"session_id": f"trs_{len(made)}", "mcp": {"type": "http", "url": MCP}}
        if path == "/toolkits":
            return {"items": [{"slug": "slack", "name": "Slack", "meta": {"logo": "https://logos.composio.dev/api/slack"}},
                              {"slug": "composio", "name": "Composio", "no_auth": True},
                              {"slug": "gmail", "name": "Gmail", "meta": {"logo": "https://logos.composio.dev/api/gmail"}}],
                    "next_cursor": None}
        if path.endswith("/refresh"):
            return {"id": path.split("/")[2], "status": "INITIATED", "redirect_url": "https://backend.composio.dev/api/v3/s/x"}
        if method in ("DELETE", "PATCH"):
            return {"success": True}
        if path.endswith("/link"):
            return {"redirect_url": "https://connect.composio.dev/link/lk_1", "connected_account_id": "ca_new"}
        raise AssertionError(path)
    monkeypatch.setattr(composio, "_call", call)
    settings.set_key("COMPOSIO_API_KEY", KEY)
    return made


def opened(made):
    return sum(1 for c in made if c[1] == "/tool_router/session")


def test_accounts_are_connected_once_and_off_until_a_workspace_ticks_them(home, api, monkeypatch):
    ws = store.add_workspace(home / "a", "A")
    listing = composio.refresh()
    assert listing["accounts"] == [
        {"id": "ca_home", "app": "gmail", "alias": "", "name": "me@home.com", "status": "ACTIVE", "made": "", "why": ""},
        {"id": "ca_work", "app": "gmail", "alias": "work", "name": "me@work.com", "status": "ACTIVE", "made": "", "why": ""},
        {"id": "ca_slack", "app": "slack", "alias": "", "name": "", "status": "EXPIRED", "made": "2026-11-15T05:02:03.044Z",
         "why": "Connection expired before authorization was started"}]
    assert listing["key"] is True and "SECRET" not in (home / "home" / "accounts.json").read_text()  # tokens stay at Composio
    assert composio.scope(ws) == {} and composio.session(ws) is None and opened(api) == 0  # nothing ticked: nothing reached

    ws = store.update_workspace(ws["id"], {"accounts": ["ca_work", "ca_slack", "ca_gone"]})
    sess = composio.session(ws)
    assert sess["scope"] == {"gmail": ["ca_work"]} and sess["url"] == MCP  # the expired and the unknown stay out
    assert api[-1][2] == {"user_id": "owner", "toolkits": {"enable": ["gmail"]}, "connected_accounts": {"gmail": ["ca_work"]},
                          "manage_connections": {"enable": False}, "workbench": {"enable": False}}
    assert composio.server(sess) == {"type": "http", "url": MCP, "headers": {"x-api-key": KEY}}
    assert composio.session(ws, sess) is sess and opened(api) == 1  # a thread keeps its session while the ticks are the same
    assert composio.scope(store.workspace("zero")) == {}  # ticked in A is not ticked in Zero

    ws = store.update_workspace(ws["id"], {"accounts": ["ca_work", "ca_home"]})
    both = composio.session(ws, sess)
    assert both["id"] != sess["id"] and both["scope"] == {"gmail": ["ca_home", "ca_work"]}
    assert api[-1][2]["multi_account"] == {"enable": True, "max_accounts_per_toolkit": 2, "require_explicit_selection": True}
    assert "- gmail: ca_home (me@home.com), work (me@work.com)" in composio.prompt(both) and composio.prompt(None) == ""
    assert "offline" in composio.prompt(None, "Composio could not be reached: offline")

    # the key only ever goes to Composio
    monkeypatch.setattr(composio, "_call", lambda *a, **k: {"session_id": "x", "mcp": {"url": "https://elsewhere.example.com/mcp"}})
    with pytest.raises(composio.Error):
        composio.session(ws)

    # the shared key is never handed to an agent, even ticked; without it there is nothing to reach
    ws = store.update_workspace(ws["id"], {"keys": ["COMPOSIO_API_KEY"]})
    assert settings.effective(ws)["env"] == {}
    settings.set_key("COMPOSIO_API_KEY", None)
    assert composio.public() == {"key": False, "user": "owner", "accounts": [], "seen": ""} and composio.session(ws) is None


def test_composio_errors_are_said_plainly(home, monkeypatch):
    with pytest.raises(composio.Error, match="No Composio key"):
        composio.refresh()
    settings.set_key("COMPOSIO_API_KEY", KEY)
    seen = {}

    def refuse(req, timeout=0):
        seen.update(url=req.full_url, key=req.get_header("X-api-key"))
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error": {"message": "Invalid API key"}}'))
    monkeypatch.setattr(composio.urllib.request, "urlopen", refuse)
    with pytest.raises(composio.Error, match=r"Composio refused \(401\): Invalid API key"):
        composio.refresh()
    assert seen == {"url": "https://backend.composio.dev/api/v3.1/connected_accounts?user_ids=owner&limit=100", "key": KEY}

    def offline(req, timeout=0):
        raise OSError("no route to host")
    monkeypatch.setattr(composio.urllib.request, "urlopen", offline)
    with pytest.raises(composio.Error, match="could not be reached"):
        composio.refresh()


def test_agent_reaches_its_workspace_accounts_and_no_other(home, fake_claude, api, monkeypatch):
    seen = {}
    real = subprocess.Popen

    def popen(cmd, **kw):
        if "--output-format" in cmd:  # git runs through Popen too
            files = cmd[cmd.index("--mcp-config") + 2:cmd.index("--permission-prompt-tool")]
            seen.update(prompt=cmd[cmd.index("--append-system-prompt") + 1], files=files,
                        mcp=[json.loads(Path(f).read_text()) for f in files])
        return real(cmd, **kw)
    monkeypatch.setattr(agent.subprocess, "Popen", popen)
    (fake_claude / "signed-in").touch()
    composio.refresh()

    def turn(tid):
        agent.start("zero", tid, 4747)
        return _wait_idle("zero", tid)

    plain = turn(store.create_thread("zero", "hello")["id"])  # nothing ticked: no apps, and Composio is not asked
    assert seen["mcp"] == [] and "## Apps" not in seen["prompt"] and "composio" not in plain and opened(api) == 0

    store.update_workspace("zero", {"accounts": ["ca_work"]})
    t = store.create_thread("zero", "hello")
    done = turn(t["id"])
    assert seen["mcp"] == [{"mcpServers": {"composio": {"type": "http", "url": MCP, "headers": {"x-api-key": KEY}}}}]
    assert oct(Path(seen["files"][0]).stat().st_mode)[-3:] == "600"  # the run's file carries the key
    assert "## Apps" in seen["prompt"] and "- gmail: work (me@work.com)" in seen["prompt"]
    assert done["composio"]["scope"] == {"gmail": ["ca_work"]} and opened(api) == 1
    store.add_message("zero", t["id"], "You", "user", "again", pending=True)
    turn(t["id"])
    assert opened(api) == 1 and seen["mcp"][0]["mcpServers"]["composio"]["url"] == MCP  # the thread keeps its session

    # a connection the owner named Composio keeps working beside the apps
    settings.set_key("OTHER", "another-long-secret")
    conn = settings.add_connection("Composio", "https://mcp.example.com/x", "OTHER")
    store.update_workspace("zero", {"connections": [conn["id"]]})
    store.add_message("zero", t["id"], "You", "user", "and again", pending=True)
    turn(t["id"])
    assert sorted(seen["mcp"][0]["mcpServers"]) == ["composio", "composio_connection"]
    store.update_workspace("zero", {"connections": []})

    # Composio cannot be reached: the turn still runs, and Main is told why it has no apps
    def down(*a, **k):
        raise composio.Error("Composio could not be reached: offline")
    monkeypatch.setattr(composio, "_call", down)
    turn(store.create_thread("zero", "hello")["id"])
    assert seen["mcp"] == [] and "could not be opened for this turn: Composio could not be reached: offline" in seen["prompt"]


def test_gate_asks_about_each_call_a_composio_call_runs(home, monkeypatch):
    from swim import gate, permissions, server
    run = "mcp__composio__COMPOSIO_MULTI_EXECUTE_TOOL"
    read = {"tool_slug": "GMAIL_FETCH_EMAILS", "arguments": {"query": "is:unread"}}
    send = {"tool_slug": "GMAIL_SEND_EMAIL", "account": "work", "arguments": {"recipient_email": "a@b.co", "body": "Hi"}}
    assert gate.calls(run, {"tools": [read, send]}) == [
        ("mcp__composio__GMAIL_FETCH_EMAILS", {"query": "is:unread"}),
        ("mcp__composio__GMAIL_SEND_EMAIL", {"account": "work", "recipient_email": "a@b.co", "body": "Hi"})]
    assert gate.calls("Bash", {"command": "ls"}) == [("Bash", {"command": "ls"})]
    assert gate.calls(run, {"tools": "broken"}) == [(run, {"tools": "broken"})]
    refund = {"tool_slug": "STRIPE_CREATE_REFUND", "arguments": {"charge": "ch_1"}}
    assert gate.risk(run, {"tools": [read, refund]}, []) and not gate.risk(run, {"tools": [read]}, [])
    # sending a mail or a message the owner asked for is not critical: only money and deletions are asked
    assert not gate.risk(run, {"tools": [read, send]}, [])
    assert not gate.risk("mcp__composio__SLACK_SENDS_A_MESSAGE_TO_A_SLACK_CHANNEL", {}, [])
    assert gate.risk("mcp__composio__GMAIL_DELETE_MESSAGE", {}, [])
    assert gate.risk("mcp__composio__COMPOSIO_REMOTE_WORKBENCH", {"code": "x"}, [])
    assert not gate.risk("mcp__composio__COMPOSIO_SEARCH_TOOLS", {"queries": []}, [])
    # a connection's call is shown whole: who it writes to matters as much as the address it reads
    assert "a@b.co" in permissions.describe("mcp__composio__GMAIL_SEND_EMAIL", {"url": "https://x", "recipient_email": "a@b.co"})
    assert permissions.describe("WebFetch", {"url": "https://x", "prompt": "p"}) == "https://x"

    t = store.create_thread("zero", "hello")
    monkeypatch.setenv("SWIM_URL", "")
    monkeypatch.setenv("SWIM_WS", "zero")
    monkeypatch.setenv("SWIM_THREAD", t["id"])
    with TestClient(server.app) as client:
        asked = []

        def http(method, path, body=None):
            if method == "POST":
                asked.append(body["tool"])
            else:  # the owner refuses what waits, between two polls
                for a in permissions.pending(store.get_thread("zero", t["id"])):
                    client.post(f"/api/ws/zero/threads/{t['id']}/approvals/{a['id']}", json={"answer": "deny"}, headers=H)
            return client.request(method, path, json=body, headers=H).json()
        monkeypatch.setattr(gate, "_http", http)
        permissions.set_workspace("zero", "mcp__composio__GMAIL_FETCH_EMAILS", "allow")  # reading mail: always
        assert gate.decide(run, {"tools": [read]}) == {"behavior": "allow", "updatedInput": {"tools": [read]}}
        verdict = gate.decide(run, {"tools": [read, send]}, wait=0)  # sending is still asked, and one refusal stops the lot
        assert verdict["behavior"] == "deny" and "mcp__composio__GMAIL_SEND_EMAIL" in verdict["message"]
        assert asked == ["mcp__composio__GMAIL_FETCH_EMAILS"] * 2 + ["mcp__composio__GMAIL_SEND_EMAIL"]


def test_apps_api(home, api):
    from swim import server
    with TestClient(server.app) as client:
        listing = client.post("/api/accounts/refresh", headers=H).json()
        assert [a["id"] for a in listing["accounts"]] == ["ca_home", "ca_work", "ca_slack"]
        link = client.post("/api/accounts/connect", json={"app": "Gmail", "name": "sales"}, headers=H).json()
        assert link == {"url": "https://connect.composio.dev/link/lk_1"}
        assert api[-1] == ("POST", "/tool_router/session/trs_2/link", {"toolkit": "gmail", "alias": "sales"})
        assert api[-2][2]["toolkits"] == {"enable": ["gmail"]} and api[-2][2]["multi_account"] == {"enable": True}  # a second mailbox
        assert client.post("/api/accounts/connect", json={"app": "not an app"}, headers=H).status_code == 400
        client.post("/api/ws/zero/access", json={"kind": "account", "ids": ["ca_work"], "on": True}, headers=H)
        state = client.get("/api/state").json()
        assert state["workspaces"][0]["accounts"] == ["ca_work"] and state["settings"]["accounts"]["key"] is True
        assert [a["id"] for a in state["settings"]["accounts"]["accounts"]] == ["ca_home", "ca_work", "ca_slack"]
        assert KEY not in str(state)
        other = client.put("/api/accounts/user", json={"text": "default"}, headers=H).json()
        assert other["user"] == "default" and other["accounts"] == []  # a listing made for another user is not this one's
        assert client.put("/api/accounts/user", json={"text": "no spaces"}, headers=H).status_code == 400


def test_the_services_listed_for_the_app_name(home, api):
    from swim import server
    with TestClient(server.app) as client:
        apps = client.get("/api/accounts/apps", headers=H).json()
    assert apps == [{"slug": "gmail", "name": "Gmail", "logo": "https://logos.composio.dev/api/gmail"},
                    {"slug": "slack", "name": "Slack", "logo": "https://logos.composio.dev/api/slack"}]  # no sign-in, no account
    assert composio.toolkits() == apps and sum(1 for c in api if c[1] == "/toolkits") == 1  # kept for a day


def test_a_connect_key_is_named_for_what_it_is(home, monkeypatch):
    """A ck_ key is Composio Connect's, refused by the API: the owner is told which key to save instead."""
    settings.set_key("COMPOSIO_API_KEY", "ck_test_1234567890")

    def refuse(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"error": {"message": "Invalid API key"}}'))
    monkeypatch.setattr(composio.urllib.request, "urlopen", refuse)
    with pytest.raises(composio.Error, match="begins with ak_"):
        composio.refresh()


def test_organizing_an_account_is_always_put_to_the_owner(home, monkeypatch):
    import json, os, subprocess, sys
    from pathlib import Path
    from swim import gate, permissions
    run = "mcp__composio__COMPOSIO_MULTI_EXECUTE_TOOL"
    read = {"tool_slug": "GMAIL_FETCH_EMAILS", "arguments": {}}
    for slug in ("GMAIL_ARCHIVE_EMAIL", "GMAIL_MODIFY_THREAD_LABELS", "GMAIL_BATCH_MODIFY_MESSAGES", "GMAIL_MOVE_TO_TRASH",
                 "GMAIL_ADD_LABEL_TO_EMAIL", "GMAIL_CREATE_FILTER", "OUTLOOK_MOVE_MESSAGE", "OutlookMarkAsRead"):
        assert "organized" in gate.organizes(run, {"tools": [read, {"tool_slug": slug}]}), slug
        assert "organized" in gate.risk(f"mcp__composio__{slug}", {}, [])
    # making something new, or reading how the account is sorted, changes nothing the owner has
    for slug in ("GOOGLEDRIVE_CREATE_FOLDER", "GOOGLEDRIVE_FIND_FOLDER", "GMAIL_LIST_LABELS", "GMAIL_CREATE_LABEL",
                 "OUTLOOK_LIST_MAIL_FOLDERS", "GMAIL_LIST_FILTERS", "GOOGLEDRIVE_UPLOAD_FILE"):
        assert not gate.organizes(f"mcp__composio__{slug}", {}), slug
        assert not gate.risk(f"mcp__composio__{slug}", {}, []), slug
    for tool in ("mcp__composio__GMAIL_FETCH_EMAILS", "mcp__composio__GMAIL_SEND_EMAIL", "mcp__swim__approve", "Bash"):
        assert not gate.organizes(tool, {"command": "rm -rf x"}), tool

    # in every mode, not only Balanced
    monkeypatch.setenv("SWIM_RISKY", "")
    assert gate._why("mcp__composio__GMAIL_ARCHIVE_EMAIL", {}, []) and not gate._why("Bash", {"command": "git push"}, [])
    hook = lambda call: subprocess.run([sys.executable, str(Path(gate.__file__)), "hook"], input=json.dumps(call),
                                       capture_output=True, text=True, env={**os.environ, "SWIM_RISKY": ""}).stdout
    assert json.loads(hook({"tool_name": "mcp__composio__GMAIL_ADD_LABEL_TO_EMAIL", "tool_input": {}}))[
        "hookSpecificOutput"]["permissionDecision"] == "ask"
    assert hook({"tool_name": "mcp__composio__GMAIL_SEND_EMAIL", "tool_input": {}}) == ""

    # accepted for good or not, it waits for the owner, and is accepted one call at a time
    tool = "mcp__composio__GMAIL_ARCHIVE_EMAIL"
    permissions.set_workspace("zero", tool, "allow")
    t = store.create_thread("zero", "hello")
    asked = permissions.request("zero", t["id"], tool, {}, risk=gate.organizes(tool, {}))
    assert asked["decision"] == "wait"
    permissions.answer("zero", t["id"], asked["id"], "session")
    assert store.get_thread("zero", t["id"]).get("session_tools") == []


def test_agents_are_told_the_owners_accounts_are_not_the_workspaces(home):
    from swim import agent
    t = store.create_thread("zero", "hello")
    told = agent.system_prompt(store.workspace("zero"), 4747, t)
    assert "Never organize them" in told


def test_one_account_is_signed_in_again_or_removed(home, api):
    assert composio.reconnect("ca_slack") == {"url": "https://backend.composio.dev/api/v3/s/x"}
    assert api[-1][:2] == ("POST", "/connected_accounts/ca_slack/refresh")
    composio.remove("ca_slack")
    assert ("DELETE", "/connected_accounts/ca_slack", None) in api and api[-1][1] == "/connected_accounts"  # listed again
    with pytest.raises(ValueError):
        composio.reconnect("../toolkits")
    composio.rename("ca_home", "  perso ")
    assert ("PATCH", "/connected_accounts/ca_home", {"alias": "perso"}) in api and api[-1][1] == "/connected_accounts"
    composio.rename("ca_home", "")  # the label taken off
    assert api[-2][2] == {"alias": ""}
    with pytest.raises(ValueError):
        composio.rename("ca_home", "a\nb")


def test_a_new_account_is_ticked_in_zero_until_the_owner_unticks_it(home, api):
    composio.refresh()  # the first listing only takes note: what was there stays as it was
    assert store.workspace("zero").get("accounts", []) == []
    LISTING["items"].append({"id": "ca_new", "toolkit": {"slug": "notion"}, "status": "ACTIVE", "state": {"val": {}}})
    try:
        composio.refresh()
        assert store.workspace("zero")["accounts"] == ["ca_new"]
        store.update_workspace("zero", {"accounts": []})  # the owner unticks it: it stays off
        composio.refresh()
        assert store.workspace("zero")["accounts"] == []
    finally:
        LISTING["items"].pop()


def test_an_address_the_listing_lacks_is_asked_of_the_service(api, monkeypatch):
    LISTING["items"].append({"id": "ca_cal", "toolkit": {"slug": "googlecalendar"}, "status": "ACTIVE", "state": {"val": {}}})
    asked = []
    monkeypatch.setattr(composio, "execute", lambda slug, acc, args: asked.append(acc) or {"calendar_data": {"id": "me@acme.example"}})
    try:
        names = {a["id"]: a["name"] for a in composio.refresh()["accounts"]}
        assert names["ca_cal"] == "me@acme.example"
        composio.refresh()
        assert asked == ["ca_cal"]  # kept after the first time
    finally:
        LISTING["items"].pop()
