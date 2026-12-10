"""Reports to Swim's makers (reports.py): read out of a reply, scrubbed of what is private, sent by the owner only."""
from pathlib import Path

from fastapi.testclient import TestClient

from swim import agent, people, permissions, reports, settings, store
from test_swim import H, home  # noqa: F401  (the fixture)

REPLY = """Found one.

```report
kind: bug
title: Projector crashes for Acme Robotics
where: desktop/main.js:228

TypeError at /Users/jdoe/Local Sites/swim/desktop/main.js:228:66 while Jane Park's call played.
Mail jane@acme.example or call 514-555-0199. Token: ghp_abcdefghijklmnopqrstuvwxyz0123 and key=sk-live-1234567890abcdefXYZ.
Seen on https://intranet.acme.example/deals?id=4 and http://localhost:5173/x?token=abc from swarm-mac.tail1234.ts.net (10.0.0.12).
```"""


def _setup(home):  # noqa: F811
    people.create({"name": "Jane Park", "company": "Acme"}, by="you", force=True)
    settings.set_key("STRIPE_API_KEY", "rk_live_supersecretvalue")
    folder = home / "acme"
    folder.mkdir()
    store.add_workspace(str(folder), name="Acme Robotics")


def test_a_report_is_scrubbed_before_anyone_sees_it(home):  # noqa: F811
    _setup(home)
    body, found = reports.parse(REPLY.replace("Token: ghp", "And rk_live_supersecretvalue, ghp"))
    assert body == "Found one."
    r = found[0]
    text = r["title"] + r["body"]
    for private in ("Acme Robotics", "Jane Park", "jdoe", "jane@", "514-555", "ghp_", "sk-live", "rk_live",
                    "intranet", "tail1234", "10.0.0.12", "token=abc"):
        assert private not in text, private
    assert "~/Local Sites/swim/desktop/main.js:228:66" in r["body"] and "http://localhost:5173/x" in r["body"]
    assert r["kind"] == "bug" and r["where"] == "desktop/main.js:228"
    assert {"someone's name", "a workspace's name", "your home folder", "an address", "a token", "a key"} <= set(r["taken"])
    assert r["context"][0].startswith("Swim ") and len(r["context"]) == 3
    assert reports.parse("Nothing.") == ("Nothing.", None)
    clean = "The `when` field of a habit is lost after 2026-12-09 at 10:52, see swim/habits.py:42 and commit 3f2a1c9."
    assert reports.scrub(clean) == (clean, {})  # what is Swim's stays


def test_swims_own_paths_become_the_repositorys():
    code = Path(reports.__file__).resolve().parent.parent
    assert reports.scrub(f"at {code}/swim/agent.py:12")[0] == "at swim/agent.py:12"


def test_only_the_owner_sends_and_the_token_is_never_an_agents(home, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(reports, "_call", lambda method, path, body=None: calls.append((method, path, body)) or {"number": 7, "html_url": "https://github.com/x/y/issues/7"})
    t = agent._finish("zero", store.create_thread("zero", "Bug")["id"], REPLY)
    m = next(x for x in t["messages"] if x.get("reports"))
    assert t["needs_you"]
    from swim.server import app
    with TestClient(app) as c:
        at = f"/api/ws/zero/threads/{t['id']}/reports"
        badge = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        assert c.post(at, json={"message": m["id"], "do": "send"}, headers=badge).status_code == 403
        assert c.post("/api/reports/token", json={"token": "x"}, headers=badge).status_code in (401, 403)
        assert c.post("/api/reports/token", json={"token": "github_pat_owner"}, headers=H).json()["ready"]
        r = c.post(at, json={"message": m["id"], "do": "send", "fields": {"kind": "idea", "body": "Seen by Jane Park."}}, headers=H)
        assert r.status_code == 200, r.text
        sent = next(x for x in r.json()["messages"] if x["id"] == m["id"])["reports"][0]
        assert sent["issue"]["number"] == 7 and not r.json()["needs_you"]
        assert c.post(at, json={"message": m["id"], "do": "send"}, headers=H).status_code == 400  # sent already
    method, path, body = calls[0]
    assert method == "POST" and path == f"/repos/{reports.REPO}/issues" and body["labels"] == ["enhancement"]
    assert "Jane Park" in body["body"]  # not in People here: Swim cannot know her, only the agent filters her out
    assert "Swim " in body["body"] and "read and sent by its owner" in body["body"]
    assert reports.KEY not in settings.effective({**store.workspace("zero"), "keys": [reports.KEY]})["env"]


def test_fix_it_opens_a_thread_where_swims_code_is_on_opus_or_fable_only(home, monkeypatch):  # noqa: F811
    t = agent._finish("zero", store.create_thread("zero", "Bug")["id"], REPLY)
    m = next(x for x in t["messages"] if x.get("reports"))
    monkeypatch.setattr(reports, "source", lambda: ("", "Swim's own code is in no workspace yet."))
    assert not reports.status()["fix"] and reports.status()["fix_why"]
    try:
        reports.fix("zero", t["id"], m["id"], 0, {})
        raise AssertionError("a fix needs Swim's code in a workspace")
    except ValueError as exc:
        assert "no workspace" in str(exc)
    folder = home / "swimcode"
    folder.mkdir()
    wid = store.add_workspace(str(folder), name="Swim code")["id"]
    store.update_workspace(wid, {"model": "claude-sonnet-5-5"})  # a lighter model for the workspace: a fix still runs on Opus
    monkeypatch.setattr(reports, "source", lambda: (wid, ""))
    new = reports.fix("zero", t["id"], m["id"], 0, {"title": "Projector crashes"})
    assert new["workspace"] == wid and new["model"] == "claude-opus-5-5" and new["fix"]["tid"] == t["id"]
    assert new["title"] == "Fix: Projector crashes" and "Research first" in new["messages"][0]["text"]
    assert all(w in new["messages"][0]["text"] for w in ("TL;DR", "Background", "Research", "Risks"))
    got = next(x for x in store.get_thread("zero", t["id"])["messages"] if x["id"] == m["id"])["reports"][0]
    assert got["fix"] == {"wid": wid, "tid": new["id"]}
    try:
        reports.fix("zero", t["id"], m["id"], 0, {})
        raise AssertionError("one fix per report")
    except ValueError:
        pass
    assert reports.fix_model("claude-fable-5-2") == "claude-fable-5-2" and reports.fix_model("opus") == "opus"
    for light in ("claude-sonnet-5-5", "claude-haiku-5-5", "sonnet", ""):
        assert reports.fix_model(light) == "claude-opus-5-5"
    assert "sonnet" not in reports.fix_fallback("claude-opus-5-5") and "haiku" not in reports.fix_fallback("claude-fable-5-2")


def test_a_fix_runs_on_claude_code_with_a_strong_fallback():
    from swim.runners import claude
    cmd = claude.command({"program": "claude", "mode": "default", "cwd": ".", "system": "", "add_dirs": [], "plugin": "",
                          "gate": ["python3", "gate.py"], "hook": "", "mcp_file": "", "servers": {}, "never": [], "model": "claude-opus-5-5",
                          "fallback": reports.fix_fallback("claude-opus-5-5"), "effort": "", "title": "t", "risky": "",
                          "did": False, "fast": False, "session": "", "at": "", "fork": False})[0]
    at = cmd.index("--fallback-model")
    assert cmd[at + 1] == "claude-fable-5-2"
