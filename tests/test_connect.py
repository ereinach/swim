"""Command-line tools (clis.py) and the `connect` block (connect.py): a tool is a workspace's once it holds its token,
never on the owner's own login; an agent asks for what it lacks, and only the owner connects it."""
import os
import stat
import sys

from fastapi.testclient import TestClient

from swim import agent, catalog, clis, connect, gate, permissions, settings, store
from test_swim import H, home  # noqa: F401  (the fixture)


def _tool(folder, name, body):
    """A program of that name on the PATH, which prints what its token is."""
    folder.mkdir(exist_ok=True)
    p = folder / name
    p.write_text(f"#!{sys.executable}\nimport os, sys\n{body}\n", encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


def test_every_tool_names_its_program_and_its_tokens():
    got = clis.tools()
    assert {c["id"] for c in got} >= {"railway", "gh", "vercel", "fly", "supabase", "wrangler"}
    for c in got:
        assert c["commands"] and c["keys"] and all(settings.KEY_RE.fullmatch(k["name"]) and k["url"].startswith("https://") for k in c["keys"])
    assert connect._kind("supabase") == ("cli", "supabase") and connect._kind("mcp:supabase") == ("service", "supabase")
    assert connect._kind("slack") == ("app", "slack") and connect._kind("figma") == ("service", "figma")


def test_a_tool_is_a_workspaces_only_with_its_own_token(home, monkeypatch):  # noqa: F811
    for c in clis.tools():  # run by an agent of Swim, the shell already holds the tokens that are none
        for k in c["keys"]:
            monkeypatch.delenv(k["name"], raising=False)
    ws = store.workspace("zero")
    env = settings.effective(ws)["env"]
    guard = clis.guard(env)
    assert guard["RAILWAY_TOKEN"] == guard["RAILWAY_API_TOKEN"] == guard["GH_TOKEN"] == clis.NONE  # never the owner's own login
    assert agent._env(settings.effective(ws), 4747, "zero", "t1")["GH_TOKEN"] == clis.NONE
    assert "Not connected here" in clis.prompt(env) and "`railway`" in clis.prompt(env)
    settings.set_workspace_key("zero", "RAILWAY_TOKEN", "project-token-1234")
    eff = settings.effective(store.workspace("zero"))
    run = agent._env(eff, 4747, "zero", "t1")
    assert run["RAILWAY_TOKEN"] == "project-token-1234" and "RAILWAY_API_TOKEN" not in clis.guard(eff["env"])
    assert run.get("RAILWAY_API_TOKEN") != clis.NONE  # the token it has is the one the program goes by
    assert run["GH_TOKEN"] == clis.NONE
    assert "connect block" in agent.system_prompt(store.workspace("zero"), 4747) and "```connect" in agent.system_prompt(store.workspace("zero"), 4747)


def test_the_check_runs_read_only_with_the_workspaces_token(home, monkeypatch):  # noqa: F811
    if os.name == "nt":
        return
    _tool(home / "bin", "vercel", "t = os.environ.get('VERCEL_TOKEN')\nprint('ada' if t == 'good-token-123456' else 'Error: unauthorized'); sys.exit(0 if t == 'good-token-123456' else 1)")
    monkeypatch.setenv("PATH", str(home / "bin") + os.pathsep + os.environ["PATH"])
    got = clis.connect("zero", "vercel", "VERCEL_TOKEN", "bad")
    assert got["connected"] and got["installed"] and got["checked"]["ok"] is False and "unauthorized" in got["checked"]["line"]
    got = clis.connect("zero", "vercel", "VERCEL_TOKEN", "good-token-123456")
    assert got["checked"] == {**got["checked"], "ok": True, "line": "ada", "key": "VERCEL_TOKEN"}
    assert "`vercel` (Vercel)" in clis.prompt(settings.effective(store.workspace("zero"))["env"])
    off = clis.disconnect("zero", "vercel")
    assert not off["connected"] and off["checked"] is None and settings.workspace_keys("zero") == []
    # one token at a time: the account token takes the project token's place
    clis.connect("zero", "railway", "RAILWAY_TOKEN", "p-1")
    assert clis.connect("zero", "railway", "RAILWAY_API_TOKEN", "a-1")["key"] == "RAILWAY_API_TOKEN"
    assert [k["name"] for k in settings.workspace_keys("zero")] == ["RAILWAY_API_TOKEN"]


REPLY = """I need Railway to deploy.

```connect
- railway | to deploy the API and read its logs
- mcp:figma | to read the mockups
- app:slack
- not a thing!
```"""


def test_an_agent_asks_and_only_the_owner_connects(home):  # noqa: F811
    from swim.server import app
    body, items = connect.parse(REPLY)
    assert body == "I need Railway to deploy." and [i["id"] for i in items] == ["railway", "mcp:figma", "app:slack"]
    assert items[0]["why"] == "to deploy the API and read its logs" and connect.parse("Nothing.") == ("Nothing.", None)
    t = agent._finish("zero", store.create_thread("zero", "Deploy")["id"], REPLY)
    m = next(x for x in t["messages"] if x.get("connect"))
    assert len(m["connect"]) == 3 and t["needs_you"]
    with TestClient(app) as c:
        r = c.get("/api/ws/zero/connect?ids=railway,mcp:figma,app:slack,cli:nope", headers=H).json()["items"]
        assert [(x["kind"], x["connected"]) for x in r] == [("cli", False), ("service", False), ("app", False), ("", False)]
        assert r[3]["error"] and r[0]["keys"][0]["name"] == "RAILWAY_TOKEN" and "check" not in r[0]["keys"][1]
        badge = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        assert c.post("/api/ws/zero/connect", json={"id": "railway", "key": "RAILWAY_TOKEN", "value": "x"}, headers=badge).status_code == 403
        assert c.delete("/api/ws/zero/clis/railway", headers=badge).status_code == 403
        assert c.post("/api/ws/zero/connect", json={"id": "railway", "key": "PATH", "value": "x"}, headers=H).status_code == 400
        r = c.post("/api/ws/zero/connect", json={"id": "railway", "key": "RAILWAY_TOKEN", "value": "project-token-1234"}, headers=H)
        assert r.status_code == 200 and r.json()["connected"] and r.json()["key"] == "RAILWAY_TOKEN", r.text
        assert "project-token-1234" not in r.text  # a token never comes back to a page
        assert len(c.get("/api/ws/zero/connect", headers=H).json()["items"]) == len(clis.tools())
        # a server of the catalog: added, and ticked for this workspace only
        need = catalog.public()
        figma = next(s for s in need if s["id"] == "figma")
        keys = {k: "figd_secret_value" for k in figma["routes"][0]["need"]}
        r = c.post("/api/ws/zero/connect", json={"id": "mcp:figma", "keys": keys}, headers=H)
        assert r.status_code == 200 and r.json()["connected"], r.text
        conn = next(x for x in settings.connections() if x.get("service") == "figma")
        assert conn["id"] in store.workspace("zero")["connections"]
        assert c.delete("/api/ws/zero/clis/railway", headers=H).json()["connected"] is False


def test_the_gate_asks_before_a_tool_destroys_not_before_it_deploys():
    """Deploying is the owner's to ask for, and done when they do; destroying what a service holds is critical."""
    for cmd in ("wrangler d1 delete shop", "supabase db reset", "fly apps destroy api"):
        assert gate._INFRA_LOSS.search(cmd) and gate.critical("Bash", {"command": cmd}), cmd
    for cmd in ("wrangler deploy", "npx wrangler pages deploy dist", "railway up", "supabase db push", "vercel rollback",
                "fly deploy", "vercel deploy --prod", "wrangler whoami", "railway logs", "gh pr list", "supabase projects list"):
        assert not gate._INFRA_LOSS.search(cmd) and not gate.risk("Bash", {"command": cmd}, []), cmd
