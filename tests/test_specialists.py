"""The specialists Swim ships with, and what a specialist may write to people (gate.writes)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from swim import agents, gate, store
from swim.runners import claude
from test_swim import home  # noqa: F401  (fixtures)

SHIPPED = {"sdr", "demand-jenny", "asset-producer", "accountant", "project-manager", "warden"}


@pytest.fixture
def lambi(home):
    return store.add_workspace(home / "lambi", "Lambi")["id"]


def test_shipped_specialists_are_seeded_once_and_hireable(lambi):
    assert set(agents.seed_agents()) == SHIPPED
    assert SHIPPED <= {a["id"] for a in agents.listing("zero")}
    assert SHIPPED <= {a["id"] for a in agents.hireable(lambi)}
    for aid in SHIPPED:
        a = agents.get("zero", aid)
        assert a["name"] and a["description"] and "## Rhythm" in a["instructions"], aid
    assert agents.seed_agents() == []
    agents.delete("zero", "sdr")
    assert agents.seed_agents() == []  # one the owner removed stays removed
    assert "sdr" not in {a["id"] for a in agents.listing("zero")}


def test_a_specialist_is_told_how_it_writes_to_people(lambi):
    agents.seed_agents()
    agents.hire(lambi, "project-manager")
    text = agents.prompt(lambi, "project-manager")
    assert "### Writing to people" in text and f"/api/ws/{lambi}/mail" in text
    assert "### When something is urgent" in text and "30 minutes" in text and f"/api/ws/{lambi}/calendar" in text


def test_an_urgent_booking_has_no_guest():
    book = "mcp__composio__GOOGLECALENDAR_CREATE_EVENT"
    assert gate.writes(book, {"summary": "Urgent: a key leaked", "start_datetime": "2026-12-16T10:00"}) == ""
    assert gate.writes(book, {"summary": "x", "attendees": ["paul@example.com"]}) == gate.GUESTS_WHY
    assert gate.writes(RUN, {"tools": [{"tool_slug": "GOOGLECALENDAR_UPDATE_EVENT", "arguments": {"attendees": ["a@b.co"]}}]})


RUN = "mcp__composio__COMPOSIO_MULTI_EXECUTE_TOOL"


@pytest.mark.parametrize("tool, given", [
    ("mcp__composio__GMAIL_SEND_EMAIL", {}),
    ("mcp__composio__GMAIL_REPLY_TO_THREAD", {}),
    ("mcp__composio__GMAIL_SEND_DRAFT", {}),
    ("mcp__composio__GMAIL_FORWARD_MESSAGE", {}),
    ("mcp__composio__OUTLOOK_SEND_EMAIL", {}),
    ("mcp__composio__SLACK_SEND_MESSAGE", {}),
    ("mcp__composio__SLACK_CHAT_POST_MESSAGE", {}),
    ("mcp__composio__GMAIL_CREATE_EMAIL_DRAFT", {}),
    ("mcp__composio__COMPOSIO_PROXY_EXECUTE", {}),
    ("mcp__resend__send-email", {}),
    (RUN, {"tools": [{"tool_slug": "GMAIL_FETCH_EMAILS"}, {"tool_slug": "GMAIL_SEND_EMAIL", "arguments": {"recipient_email": "a@b.co"}}]}),
    ("Bash", {"command": "curl -X POST https://api.resend.com/emails -d '{}'"}),
    ("Bash", {"command": "curl -X POST https://slack.com/api/chat.postMessage -d 'text=hi'"}),
    ("Bash", {"command": "python3 -c 'import smtplib; smtplib.SMTP(\"smtp.gmail.com\")'"}),
    ("Bash", {"command": "echo hi | mail -s hello paul@example.com"}),
])
def test_a_specialist_never_writes_to_people_itself(tool, given):
    assert gate.writes(tool, given) == gate.WRITES_WHY


@pytest.mark.parametrize("tool, given", [
    ("mcp__composio__GMAIL_FETCH_EMAILS", {}),
    ("mcp__composio__GMAIL_FETCH_MESSAGE_BY_THREAD_ID", {}),
    ("mcp__composio__COMPOSIO_SEARCH_TOOLS", {}),
    ("mcp__composio__GOOGLECALENDAR_FIND_FREE_SLOTS", {}),
    ("mcp__google-ads__search", {}),
    ("mcp__swim__approve", {}),
    (RUN, {"tools": [{"tool_slug": "GMAIL_FETCH_EMAILS"}]}),
    ("Bash", {"command": "curl -s \"$SWIM_URL/api/ws/x/mail?q=invoice\""}),
    ("Bash", {"command": "ffmpeg -i in.mp4 -vf scale=1080:1920 out.mp4"}),
    ("Read", {"file_path": "/tmp/x"}),
])
def test_reading_and_working_is_not_writing(tool, given):
    assert gate.writes(tool, given) == ""


def _hook(call: dict, **env) -> str:
    return subprocess.run([sys.executable, str(Path(gate.__file__)), "hook"], input=json.dumps(call), capture_output=True,
                          text=True, env={**os.environ, "SWIM_DIRS": "/w", "SWIM_RISKY": "", **env}).stdout


def test_the_hook_refuses_it_in_every_mode():
    send = {"tool_name": "mcp__composio__GMAIL_SEND_EMAIL", "tool_input": {}, "cwd": "/w"}
    for risky in ("", "1", "prod", "go"):  # Free has no risk level either: the hook is there for a specialist
        out = json.loads(_hook(send, SWIM_SPECIALIST="sdr", SWIM_RISKY=risky))["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny" and "reply:" in out["permissionDecisionReason"]
    assert _hook(send, SWIM_SPECIALIST="") == ""  # Main: the owner's preferences decide, as before


def test_the_approval_gate_refuses_it_too(monkeypatch):
    monkeypatch.setenv("SWIM_SPECIALIST", "sdr")
    verdict = gate.decide(RUN, {"tools": [{"tool_slug": "GMAIL_REPLY_TO_THREAD"}]})  # never reaches Swim
    assert verdict["behavior"] == "deny"


def test_a_specialist_keeps_the_hook_in_free_mode():
    job = {"hook": "gate", "risky": "", "mode": "evil"}
    assert "PreToolUse" not in claude._settings(job)["hooks"]
    pre = claude._settings({**job, "specialist": "sdr"})["hooks"]["PreToolUse"]
    assert pre[0]["matcher"] == "*" and pre[0]["hooks"][0]["command"] == "gate hook"
    assert "hooks" in claude.FEATURES


def test_ad_platforms_are_in_the_catalog_and_spending_is_asked():
    import json
    ids = {s["id"]: s for s in json.loads((Path(gate.__file__).parent / "catalog.json").read_text())["services"]}
    assert ids["google-ads"]["routes"][0]["via"] == "local" and ids["meta-ads"]["routes"][0]["url"] == "https://mcp.facebook.com/ads"
    for tool in ("mcp__meta-ads__create_campaign", "mcp__meta-ads__update_adset_budget", "mcp__meta-ads__activate_ad",
                 "mcp__google-ads__campaigns_update_budget"):
        assert "ad money" in gate.critical(tool, {}), tool
    for tool in ("mcp__meta-ads__get_insights", "mcp__google-ads__search_search",
                 "mcp__google-ads__criteria_manage_negative_keywords", "mcp__meta-ads__list_campaigns"):
        assert gate.critical(tool, {}) == "", tool


def test_an_ad_platforms_api_from_the_shell_is_ad_money_too():
    def bash(cmd):
        return gate.critical("Bash", {"command": cmd})
    g = "https://graph.facebook.com/v21.0"
    for cmd in (f"curl -X POST {g}/act_1/campaigns -d name=x -d status=ACTIVE",
                f"curl {g}/23851 -F daily_budget=5000 -H \"Authorization: Bearer $META_ADS_ACCESS_TOKEN\"",
                f"curl -s {g}/act_1/insights > /tmp/a.json && curl --request POST {g}/23851 --data status=ACTIVE",
                f"python3 -c \"import requests; requests.post('{g}/23851', data={{'status': 'ACTIVE'}})\"",
                f"python3 - <<'PY'\nimport urllib.request\nurllib.request.urlopen('{g}/23851', data=b'status=ACTIVE')\nPY",
                f"http POST graph.facebook.com/v21.0/23851 status=ACTIVE",
                "curl -X POST https://googleads.googleapis.com/v18/customers/1/campaignBudgets:mutate -d @b.json"):
        assert "ad money" in bash(cmd), cmd
    for cmd in (f"curl -s -H \"Authorization: Bearer $META_ADS_ACCESS_TOKEN\" '{g}/act_1/insights?fields=spend'",
                f"curl -G {g}/act_1/campaigns -d fields=id,status",
                f"curl -s {g}/act_1/adsets | python3 -m json.tool",
                f"curl -s {g}/act_1/insights -o /tmp/a.json; curl -s -X POST \"$SWIM_URL/api/ws/x/records/task\" -d '{{}}'",
                "grep -rn graph.facebook.com tools/",
                "python3 tools/report.py --since 2026-12-01"):
        assert bash(cmd) == "", cmd


def test_demand_jenny_ships_with_her_skills(lambi):
    agents.seed_agents()
    agents.hire(lambi, "demand-jenny")
    jenny = agents.get("zero", "demand-jenny")
    mine = {s["id"] for s in agents.mine(lambi, jenny)}
    assert {"ads", "ad-creative", "conversion-tracking", "product-marketing", "seo-audit"} <= mine
    assert not (jenny["dir"] / "skills").exists()  # in Zero's library, not copies
    assert mine <= {s["id"] for s in agents.library("zero")}
    text = agents.prompt(lambi, "demand-jenny")
    assert "Demand Jenny" in text and "knowledge/demand/product-marketing.md" in text
    ads = next(s for s in agents.mine(lambi, jenny) if s["id"] == "ads")
    assert f"- `/ads` `{ads['path']}`" in text and len(text) < 40000  # named in her brief at its task: the path alone, nothing pasted in full
    assert "Running paid campaigns" in text and "with `ads`" in text
