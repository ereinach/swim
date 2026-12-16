"""The Tools slider and the per-tool preferences (permissions.LEVELS, further, ask_again): issue #2."""
from fastapi.testclient import TestClient

from swim import permissions, server, settings, store
from test_swim import home  # noqa: F401

OWN = {"X-Swim": "1"}


def _ws(home, mode=""):  # noqa: F811
    folder = home / "proj"
    folder.mkdir(exist_ok=True)
    wid = store.add_workspace(str(folder), name="Proj")["id"]
    if mode:
        store.update_workspace(wid, {"permission_mode": mode})
    return wid


def test_each_notch_says_what_it_lets_through_by_itself():
    assert set(store.TOOL_NOTCHES) <= set(permissions.LEVELS) and set(store.PERMISSION_MODES) == set(permissions.LEVELS)
    assert permissions.level("acceptEdits", "Read") == "level"
    assert permissions.level("acceptEdits", "Write") == "folder"
    assert permissions.level("acceptEdits", "Bash") == "ask"
    assert permissions.level("auto", "Bash") == "judge"
    assert permissions.level("auto", "mcp__x__send") == "judge"
    for mode in ("bypassPermissions", "evil"):
        assert {permissions.level(mode, t) for t in ("Bash", "Write", "WebFetch", "mcp__x__send")} == {"level"}
    assert permissions.level("default", "Edit") == "ask"


def test_an_allow_saved_in_a_thread_goes_further_than_a_stricter_notch(home):  # noqa: F811
    wid = _ws(home, "acceptEdits")
    for tool in ("Bash", "Write", "Read"):
        permissions.set_workspace(wid, tool, "allow")
    permissions.set_workspace(wid, "WebFetch", "deny")
    permissions.set_global("WebSearch", "allow")  # Settings' own: not the workspace's to reset
    assert permissions.further(store.workspace(wid)) == ["Bash", "Write"]  # Read is let through by Careful anyway
    store.update_workspace(wid, {"permission_mode": "auto"})
    assert permissions.further(store.workspace(wid)) == ["Bash", "Write"]  # Balanced's judge would stop some
    store.update_workspace(wid, {"permission_mode": "evil"})
    assert permissions.further(store.workspace(wid)) == []  # Free runs them all: the allow changes nothing
    store.update_workspace(wid, {"permission_mode": ""})  # following Settings, Careful by default
    assert settings.preferences()["permission_mode"] == "acceptEdits"
    assert permissions.further(store.workspace(wid)) == ["Bash", "Write"]


def test_make_them_ask_again_resets_only_the_workspaces_own_and_only_for_the_owner(home):  # noqa: F811
    wid = _ws(home, "acceptEdits")
    permissions.set_workspace(wid, "Bash", "allow")
    permissions.set_workspace(wid, "Read", "allow")
    permissions.set_global("WebSearch", "allow")
    c = TestClient(server.app)
    t = store.create_thread(wid, "Hi")
    agent = {**OWN, "X-Swim-Agent": permissions.badge(wid, t["id"])}
    assert c.post(f"/api/ws/{wid}/tools/ask-again", headers=agent).status_code == 403
    assert store.workspace(wid)["tools"]["Bash"] == "allow"
    got = c.post(f"/api/ws/{wid}/tools/ask-again", headers=OWN).json()
    assert got == {"asked": ["Bash"]}
    tools = store.workspace(wid)["tools"]
    assert tools["Bash"] == "ask" and tools["Read"] == "allow"
    assert permissions.global_prefs()["WebSearch"] == "allow"  # never touched from a workspace
    assert permissions.resolve(store.workspace(wid), "Bash") == "ask"


def test_the_page_is_given_the_table_it_draws_the_list_from(home):  # noqa: F811
    _ws(home)
    state = TestClient(server.app).get("/api/state", headers=OWN).json()
    assert state["tools"]["levels"]["acceptEdits"]["tools"]["Write"] == "folder"
