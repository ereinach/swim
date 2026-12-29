"""Keys kept out of an agent's shell: a token that can spend is its MCP server's alone (shellkeys.py)."""
import io
import json

import pytest

from swim import access, agent, catalog, settings, shellkeys, store
from test_swim import home  # noqa: F401  (fixture)

W, R = "META_ADS_ACCESS_TOKEN", "META_ADS_READ_TOKEN"


def test_the_catalog_names_what_is_held():
    assert shellkeys.held() == {W: {"shell": R, "service": "Meta Ads"}}


def test_the_spending_key_reaches_its_server_never_the_shell(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(shellkeys, "CHECKS", {R: lambda token: ""})
    monkeypatch.setenv(W, "inherited")  # even one Swim's own process holds
    settings.set_key(W, "writes")
    settings.set_key(R, "reads")
    conn = catalog.add("meta-ads")["connection"]
    access.grant("zero", "key", [W, R], True)
    access.grant("zero", "connection", [conn["id"]], True)
    eff = settings.effective(store.workspace("zero"))
    assert W not in eff["env"] and eff["env"][R] == "reads" and W in eff["unset"]
    assert eff["mcp"]["meta_ads"]["headers"] == {"Authorization": "Bearer writes"}
    env = agent._env(eff, 4747, "zero", "t1")
    assert W not in env and env[R] == "reads"
    told = shellkeys.prompt(store.workspace("zero"))
    assert f"`{W}`) is its server's alone" in told and f"use `${R}`" in told
    assert shellkeys.reads(store.workspace("zero"), W) == "reads"  # Swim's own reads take the read-only one


def test_a_read_key_that_can_write_or_was_not_checked_is_not_given(home, monkeypatch):  # noqa: F811
    asked = []

    def check(token):
        asked.append(token)
        if token == "down":
            raise OSError("no network")
        return "it may change the account (ads_management)" if token == "writes-too" else ""
    monkeypatch.setattr(shellkeys, "CHECKS", {R: check})
    settings.set_key(R, "writes-too")
    access.grant("zero", "key", [R], True)
    eff = settings.effective(store.workspace("zero"))
    assert R not in eff["env"] and R in eff["unset"] and "ads_management" in eff["held"][R]
    settings.effective(store.workspace("zero"))
    assert asked == ["writes-too"]  # asked of the service once, then kept
    settings.set_key(R, "down")
    assert R not in settings.effective(store.workspace("zero"))["env"]  # not checked: not given
    settings.set_key(R, "fine")
    assert settings.effective(store.workspace("zero"))["env"][R] == "fine"
    assert shellkeys.refused("SOME_OTHER_KEY", "x")  # no way to check: never given in a held key's place


def test_meta_says_what_a_token_may_do(monkeypatch):
    def answer(perms):
        body = json.dumps({"data": [{"permission": p, "status": s} for p, s in perms]}).encode()

        def urlopen(req, timeout=0):
            assert req.full_url == "https://graph.facebook.com/me/permissions" and req.get_header("Authorization") == "Bearer tok"
            return io.BytesIO(body)
        monkeypatch.setattr(shellkeys.urllib.request, "urlopen", urlopen)
    answer([("ads_read", "granted"), ("ads_management", "declined")])
    assert shellkeys._meta("tok") == ""
    answer([("ads_read", "granted"), ("ads_management", "granted")])
    assert "ads_management" in shellkeys._meta("tok")
    answer([])
    with pytest.raises(ValueError):
        shellkeys._meta("tok")
