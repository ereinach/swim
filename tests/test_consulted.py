import json

import pytest

from swim import agent, consulted, store
from test_swim import home  # noqa: F401  (fixture)


@pytest.fixture
def ws(home):
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    kb = store.state_dir(wid) / "knowledge" / "research"
    kb.mkdir(parents=True)
    (kb / "pricing.md").write_text("# Pricing\n")
    (home / "lambi" / "app.py").write_text("print(1)\n")
    return wid


def test_each_tool_call_names_its_sources(ws, home):
    cwd = home / "lambi"
    of = lambda tool, **inp: consulted.of_tool(ws, cwd, tool, inp)
    kb = of("Read", file_path=str(store.state_dir(ws) / "knowledge" / "research" / "pricing.md"))
    assert kb == [{"cat": "knowledge", "title": "research/pricing.md", "read": True, "ref": f"swim:doc/{ws}/research/pricing.md"}]
    assert of("Read", file_path="app.py")[0]["cat"] == "files"
    assert of("Read", file_path="/nowhere/x.md") == []
    assert of("WebFetch", url="https://www.a2ui.org/docs/spec")[0] == {"cat": "web", "title": "a2ui.org/docs/spec", "read": True, "url": "https://www.a2ui.org/docs/spec"}
    assert of("WebSearch", query="A2UI protocol")[0]["title"] == "Searched: A2UI protocol"
    assert of("mcp__composio__run", tool_slug="GMAIL_FETCH_EMAILS")[0] == {"cat": "resources", "title": "composio · GMAIL_FETCH_EMAILS", "read": True}
    src = of("Bash", command='curl -s -G "http://127.0.0.1:4747/api/ws/lambi/source" --data-urlencode "ref=swim:thread/lambi/20261122-125901-f6d0#4-6"')
    assert [x["cat"] for x in src] == ["threads"] and src[0]["ref"].endswith("#4-6")
    assert of("Bash", command='curl -s "http://127.0.0.1:4747/api/ws/lambi/records/task"')[0]["cat"] == "backlog"
    cat = of("Bash", command="cd x; sed -n 1,5p app.py > out.txt && grep -n print app.py")
    assert [(x["cat"], x["read"]) for x in cat] == [("files", True), ("files", False)]
    assert of("Bash", command="cat app.py > copy.py") and of("Bash", command="echo hi > app.py") == []
    assert of("Edit", file_path="app.py") == []


def test_a_search_shows_what_it_met_unread_and_a_fetch_reads_it(ws, home):
    seen = consulted.of_tool(ws, home, "WebSearch", {"query": "a2ui"})
    links = 'Links: [{"title":"A2UI spec","url":"https://a2ui.org/spec"},{"title":"Blog","url":"https://blog.x/a2ui"}]'
    consulted.merge(seen, consulted.found(ws, home, "WebSearch", [{"type": "text", "text": links}]))
    assert [(x["title"], x["read"]) for x in seen] == [("Searched: a2ui", True), ("A2UI spec", False), ("Blog", False)]
    assert consulted.merge(seen, consulted.of_tool(ws, home, "WebFetch", {"url": "https://a2ui.org/spec"}))
    assert seen[1]["read"] is True and len(seen) == 3
    assert not consulted.merge(seen, consulted.of_tool(ws, home, "WebFetch", {"url": "https://a2ui.org/spec"}))


def test_the_turn_keeps_them_and_the_reply_carries_them(ws, home):
    t = store.create_thread(ws, "A2UI")
    store.update_thread(ws, t["id"], run={"sent": []})
    asked = {}
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "u1", "name": "WebSearch", "input": {"query": "a2ui"}}]}}
    back = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "u1",
            "content": 'Links: [{"title":"Spec","url":"https://a2ui.org/spec"}]'}]}}
    sub = {"type": "assistant", "parent_tool_use_id": "a1",
           "message": {"content": [{"type": "tool_use", "id": "u2", "name": "WebFetch", "input": {"url": "https://a2ui.org/spec"}}]}}
    for ev in (use, back, sub):
        agent._consulted(ws, t["id"], home / "lambi", json.loads(json.dumps(ev)), asked)
    reply = "Read [the pricing](swim:doc/lambi/research/pricing.md) and https://github.com/google/a2ui."
    m = agent._finish(ws, t["id"], reply)["messages"][-1]
    assert [(x["cat"], x["title"], x["read"]) for x in m["sources"]] == [
        ("web", "Searched: a2ui", True), ("web", "Spec", True),
        ("knowledge", "research/pricing.md", False), ("web", "github.com/google/a2ui", False)]
