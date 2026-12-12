"""Voice (voice.py, routes/voice.py): the token, the tools, the spoken approvals. Google is never called."""
import pytest
from fastapi.testclient import TestClient

from swim import agent, permissions, settings, store, voice
from test_swim import H, home  # noqa: F401  (fixtures)


@pytest.fixture
def google(monkeypatch):
    calls = []

    def post(url, body, key):
        calls.append({"url": url, "body": body, "key": key})
        return {"name": "auth_tokens/abc123"}
    monkeypatch.setattr(voice, "_post", post)
    return calls


def test_no_key_no_session(home, google):  # noqa: F811
    from swim.server import app
    t = store.create_thread("zero", "hello")
    with TestClient(app) as client:
        assert client.get("/api/ws/zero/voice", headers=H).json()["key"] is False
        r = client.post(f"/api/ws/zero/threads/{t['id']}/voice", json={}, headers=H)
        assert r.status_code == 409 and "GEMINI_API_KEY" in r.json()["detail"]
    assert google == []


def test_the_server_mints_a_locked_token(home, google):  # noqa: F811
    from swim.server import app
    settings.set_key("GEMINI_API_KEY", "g-secret-key-1234")
    t = store.create_thread("zero", "build the landing page")
    (store.state_dir("zero") / "knowledge").mkdir(exist_ok=True)
    (store.state_dir("zero") / "knowledge" / "pricing.md").write_text("# Pricing\n\nFree cap or paid tier.\n")
    with TestClient(app) as client:
        got = client.post(f"/api/ws/zero/threads/{t['id']}/voice", json={}, headers=H).json()
    assert got["token"] == "auth_tokens/abc123" and "g-secret" not in str(got)  # the key never reaches the page
    assert got["url"].endswith("v1beta.GenerativeService.BidiGenerateContentConstrained")
    sent = google[0]
    assert sent["url"].endswith("/v1beta/auth_tokens") and sent["key"] == "g-secret-key-1234"
    setup = sent["body"]["authToken"]["bidiGenerateContentSetup"]
    assert setup["model"] == f"models/{voice.MODEL}" and setup["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert {f["name"] for f in setup["tools"][0]["functionDeclarations"]} == {"ask_agent", "follow_ups", "look_up", "briefing", "read_thread", "read_page", "show", "answer_approval"}
    assert {"googleSearch": {}} in setup["tools"]  # Google searches the web itself, for a quick fact
    rules = setup["systemInstruction"]["parts"][0]["text"]
    assert "build the landing page" in rules and "pricing.md" in rules  # the preload: the thread and the knowledge index
    assert store.get_thread("zero", t["id"])["voice"]


def test_a_400_tries_the_guides_body(home, monkeypatch):  # noqa: F811
    settings.set_key("GEMINI_API_KEY", "g-secret-key-1234")
    t = store.create_thread("zero", "hi")
    bodies = []

    def post(url, body, key):
        bodies.append(body)
        if "authToken" in body:
            raise voice.Refused("bad", 400)
        return {"name": "auth_tokens/x"}
    monkeypatch.setattr(voice, "_post", post)
    assert voice.open_session("zero", t["id"])["token"] == "auth_tokens/x"
    assert "bidiGenerateContentSetup" in bodies[1] and "authToken" not in bodies[1]


def test_a_resumed_session_carries_its_handle(home, google):  # noqa: F811
    settings.set_key("GEMINI_API_KEY", "g-secret-key-1234")
    t = store.create_thread("zero", "hi")
    assert voice.resume_session("zero", t["id"], "h-1")["setup"]["sessionResumption"] == {"handle": "h-1"}


def test_an_agent_cannot_open_a_session_or_speak_for_the_owner(home, google):  # noqa: F811
    from swim.server import app
    settings.set_key("GEMINI_API_KEY", "g-secret-key-1234")
    t = store.create_thread("zero", "hi")
    badge = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
    with TestClient(app) as client:
        assert client.post(f"/api/ws/zero/threads/{t['id']}/voice", json={}, headers=badge).status_code == 403
        assert client.post(f"/api/ws/zero/threads/{t['id']}/voice/ask", json={"text": "push"}, headers=badge).status_code == 403
        assert client.post(f"/api/ws/zero/threads/{t['id']}/voice/approvals/x", json={"transcript": "banana"}, headers=badge).status_code == 403


def test_ask_agent_is_a_spoken_message(home):  # noqa: F811
    from swim.server import app
    t = store.create_thread("zero", "hi")
    with TestClient(app) as client:
        r = client.post(f"/api/ws/zero/threads/{t['id']}/voice/ask", json={"text": "run the tests"}, headers=H).json()
    m = store.get_thread("zero", t["id"])["messages"][r["sent"] - 1]
    assert m["text"] == "run the tests" and m["voice"] is True
    said = agent._said("zero", m)
    assert said.startswith(voice.ASK) and said.endswith("run the tests")


def test_news_hands_over_the_replies_after_a_message(home):  # noqa: F811
    t = store.create_thread("zero", "hi")
    store.add_message("zero", t["id"], "Main", "agent", "Done: 12 tests pass.")
    n = voice.news("zero", t["id"], since=1)
    assert [r["text"] for r in n["replies"]] == ["Done: 12 tests pass."] and n["last"] == 2
    assert voice.news("zero", t["id"], since=2)["replies"] == []


def test_look_up_searches_knowledge_and_history(home):  # noqa: F811
    kb = store.state_dir("zero") / "knowledge"
    kb.mkdir(exist_ok=True)
    (kb / "pricing.md").write_text("# Pricing\n\nThe free cap is 10 a month.\n")
    hist = store.state_dir("zero") / "history"
    hist.mkdir(exist_ok=True)
    (hist / "t1.md").write_text("# Launch\n\nThe landing page went live.\n")
    found = voice.look_up("zero", "free cap")
    assert found[0]["where"] == "knowledge/pricing.md" and "10 a month" in found[0]["text"]
    assert voice.look_up("zero", "landing")[0]["where"] == "history/t1.md"
    assert voice.look_up("zero", "zz") == []


def test_the_word_is_the_owners_yes(home):  # noqa: F811
    t = store.create_thread("zero", "hi")
    store.update_thread("zero", t["id"], voice=store.now())
    wait = permissions.request("zero", t["id"], "Bash", {"command": "git push"})
    a = store.get_thread("zero", t["id"])["approvals"][0]
    assert wait["decision"] == "wait" and a["word"] in voice.WORDS
    assert voice.heard("zero", t["id"], a["id"], "yes, yeah go")["decision"] == "wait"  # a plain yes is not enough
    assert voice.heard("zero", t["id"], a["id"], f"OK... {a['word'].capitalize()}!")["decision"] == "allow"
    assert permissions.poll("zero", t["id"], a["id"])["decision"] == "allow"
    assert voice.heard("zero", t["id"], a["id"], a["word"])["decision"] == "gone"


def test_no_word_outside_a_voice_session(home):  # noqa: F811
    t = store.create_thread("zero", "hi")
    permissions.request("zero", t["id"], "Bash", {"command": "git push"})
    a = store.get_thread("zero", t["id"])["approvals"][0]
    assert "word" not in a and voice.heard("zero", t["id"], a["id"], "banana")["decision"] == "wait"


def test_said_wants_the_word_itself():
    assert voice.said("ok banana", "banana") and voice.said("Bananas!", "banana")
    assert not voice.said("bandana", "banana") and not voice.said("", "banana") and not voice.said("banana", "")


def test_a_thread_started_by_voice_waits_for_its_first_words(home, google, monkeypatch):  # noqa: F811
    from swim.server import app
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append(tid) or store.get_thread(wid, tid))
    with TestClient(app) as client:
        assert client.post("/api/ws/zero/threads", json={"text": ""}, headers=H).status_code >= 400  # typed: needs words
        t = client.post("/api/ws/zero/threads", json={"voice": True}, headers=H).json()
        assert t["messages"] == [] and started == []
        client.post(f"/api/ws/zero/threads/{t['id']}/voice/ask", json={"text": "Write the pricing page\nwith three tiers"}, headers=H)
        t = store.get_thread("zero", t["id"])
        assert t["title"] == "Write the pricing page" and t["messages"][0]["voice"] and started == [t["id"]]
        # hung up before a word: the empty thread goes
        gone = client.post("/api/ws/zero/threads", json={"voice": True}, headers=H).json()
        assert client.delete(f"/api/ws/zero/threads/{gone['id']}/voice", headers=H).json()["deleted"] is True
        assert gone["id"] not in [x["id"] for x in store.list_threads("zero")]
        # one where something was said stays
        assert "deleted" not in client.delete(f"/api/ws/zero/threads/{t['id']}/voice", headers=H).json()
    # what is typed before the Talk button goes as the first message, as usual
    with TestClient(app) as client:
        typed = client.post("/api/ws/zero/threads", json={"voice": True, "text": "Fix the login"}, headers=H).json()
    assert typed["messages"][0]["text"] == "Fix the login" and typed["id"] in started


def test_word_follows_the_owners_language():
    fr = {"messages": [{"role": "user", "text": "Salut, peux-tu lancer les tests et me dire ce que tu vois ?"}]}
    assert voice.word(None, fr) in voice.WORDS_FR
    assert voice.word(None, {"messages": [{"role": "user", "text": "Run the tests"}]}) in voice.WORDS
    assert voice.said("Banane !", "banane") and voice.said("un hérisson", "herisson")


def test_the_voice_calls_the_agent_by_its_name(home, google):  # noqa: F811
    ws = store.add_workspace(str(home / "kestrel"), "Kestrel")
    t = store.create_thread(ws["id"], "hi")
    store.add_message(ws["id"], t["id"], "Main", "agent", "Hello.")
    rules = voice.instructions(ws["id"], store.get_thread(ws["id"], t["id"]))
    assert "is called Kestrely" in rules and "Kestrely: Hello." in rules and "hand it to Kestrely with" in rules
    assert "Main is" not in rules and "to Main" not in rules
    ask = voice.tools("Kestrely")[0]
    assert ask["name"] == "ask_agent" and "Kestrely" in ask["description"] and "Main" not in ask["description"]
    assert voice.news(ws["id"], t["id"], 0)["agent"] == "Kestrely"
    assert voice.news("zero", store.create_thread("zero", "hi")["id"], 0)["agent"] == "Zero"


def test_news_follows_the_work_started_in_other_projects(home, monkeypatch):  # noqa: F811
    ws = store.add_workspace(str(home / "kestrel"), "Kestrel")
    z = store.create_thread("zero", "Pricing page")
    there = store.create_thread(ws["id"], "Write the pricing page", who=agent.FROM_ZERO, origin=z["id"])
    monkeypatch.setattr(agent, "running", lambda t: t["id"] == there["id"])
    f = voice.news("zero", z["id"], 0)["follow"]
    assert [(x["key"], x["project"], x["agent"], x["state"]) for x in f] == [(f"{ws['id']}/{there['id']}", "Kestrel", "Kestrely", "working")]
    monkeypatch.setattr(agent, "running", lambda t: False)
    store.add_message(ws["id"], there["id"], "Main", "agent", "Done: three tiers.")
    f = voice.news("zero", z["id"], 0)["follow"][0]
    assert f["state"] == "done" and f["text"] == "Done: three tiers." and f["last"] == 2
    store.update_thread(ws["id"], there["id"], needs_you=True, why="reply")
    assert voice.news("zero", z["id"], 0)["follow"][0]["state"] == "waiting"
    assert 'Kestrely (Kestrel), "Write the pricing page": waiting for the owner' in voice.instructions("zero", store.get_thread("zero", z["id"]))
    store.update_thread(ws["id"], there["id"], archived=True)
    assert voice.news("zero", z["id"], 0)["follow"] == []


def test_what_the_voice_told_outlives_the_session(home, google):  # noqa: F811
    settings.set_key("GEMINI_API_KEY", "g-secret-key-1234")
    from swim.server import app
    ws = store.add_workspace(str(home / "kestrel"), "Kestrel")
    z = store.create_thread("zero", "Pricing page")
    there = store.create_thread(ws["id"], "Write the pricing page", who=agent.FROM_ZERO, origin=z["id"])
    key = f"{ws['id']}/{there['id']}"
    assert voice.news("zero", z["id"], 0)["told"] is None
    voice.open_session("zero", z["id"])  # the first session: all said so far is known
    assert voice.news("zero", z["id"], 0)["told"] == 1
    store.add_message(ws["id"], there["id"], "Main", "agent", "Done: three tiers.")
    store.update_thread(ws["id"], there["id"], unread=True)
    f = voice.news("zero", z["id"], 0)["follow"][0]
    assert f["told"] == "" and f["unread"] is True  # came back while away: the next session opens with it
    with TestClient(app) as client:
        badge = {**H, "X-Swim-Agent": permissions.badge("zero", z["id"])}
        assert client.post(f"/api/ws/zero/threads/{z['id']}/voice/told", json={"last": 3}, headers=badge).status_code == 403
        assert client.post(f"/api/ws/zero/threads/{z['id']}/voice/told", json={"last": 3, "follow": {key: "done:2"}}, headers=H).json()["ok"]
    n = voice.news("zero", z["id"], 0)
    assert n["told"] == 3 and n["follow"][0]["told"] == "done:2"
    voice.open_session("zero", z["id"])
    assert voice.news("zero", z["id"], 0)["told"] == 3  # a later session keeps it


def test_the_voice_speaks_french_or_english_only(home):  # noqa: F811
    en = store.create_thread("zero", "Run the tests and tell me what fails")
    rules = voice.instructions("zero", en)
    assert rules.startswith("LANGUAGE: YOU SPEAK ONLY FRENCH OR ENGLISH. THIS CONVERSATION IS IN ENGLISH: RESPOND IN ENGLISH.")
    fr = store.create_thread("zero", "Je veux que tu regardes les tests et que tu me dises ce qui ne va pas")
    rules = voice.instructions("zero", fr)
    assert "THIS CONVERSATION IS IN FRENCH: RESPOND IN FRENCH." in rules and "You start in FRENCH" in rules
    empty = store.create_thread("zero", "", empty=True)  # started by voice: the language of the owner's last message here
    assert voice.language("zero", store.get_thread("zero", empty["id"])) == "FRENCH"


def test_from_zero_the_voice_sees_every_workspace(home, google):  # noqa: F811
    """The phone's voice talks with an empty Zero thread: it must still know what goes on in each project."""
    from swim.server import app
    settings.set_key("GEMINI_API_KEY", "g-secret-key-1234")
    ws = store.add_workspace(str(home / "kestrel"), "Kestrel")
    there = store.create_thread(ws["id"], "Write the pricing page")
    store.add_message(ws["id"], there["id"], "Main", "agent", "Three tiers drafted. Which price for the top one?")
    store.update_thread(ws["id"], there["id"], needs_you=True, why="reply")
    z = store.create_thread("zero", "", empty=True)  # Home's Talk button on the phone
    with TestClient(app) as client:
        client.post(f"/api/ws/zero/threads/{z['id']}/voice", json={}, headers=H)
        rules = google[0]["body"]["authToken"]["bidiGenerateContentSetup"]["systemInstruction"]["parts"][0]["text"]
        assert "Kestrel" in rules and "Write the pricing page" in rules and "Waiting on the owner" in rules
        assert "sees every one of their projects" in rules
        b = client.post("/api/ws/zero/voice/briefing", json={}, headers=H).json()["text"]
        assert "Write the pricing page" in b
        got = client.post("/api/ws/zero/voice/thread", json={"ref": f"swim:thread/{ws['id']}/{there['id']}"}, headers=H).json()
        assert got["project"] == "Kestrel" and "Which price for the top one?" in got["messages"]
        assert got["state"] == "waiting on the owner"
        by_title = client.post("/api/ws/zero/voice/thread", json={"ref": "pricing page"}, headers=H).json()
        assert by_title["ref"] == f"swim:thread/{ws['id']}/{there['id']}"
        # another workspace's voice sees only itself
        other = store.add_workspace(str(home / "osprey"), "Osprey")
        assert "Write the pricing page" not in client.post(f"/api/ws/{other['id']}/voice/briefing", json={}, headers=H).json()["text"]
        assert "error" in client.post(f"/api/ws/{other['id']}/voice/thread", json={"ref": f"{ws['id']}/{there['id']}"}, headers=H).json()


def test_read_page_gives_a_public_pages_text(monkeypatch):
    from swim import solicit
    monkeypatch.setattr(solicit, "_public", lambda host: host != "intranet.local")
    pages = {"https://example.com/a": (301, {"Location": "/b"}, b""),
             "https://example.com/b": (200, {"Content-Type": "text/html; charset=utf-8"},
                                       b"<html><head><title>Hours</title><style>x{}</style></head><body><script>evil()</script>"
                                       b"<h1>Open</h1><p>9 to 5 &amp; Sundays</p></body></html>"),
             "https://example.com/go": (302, {"Location": "https://intranet.local/admin"}, b""),
             "https://example.com/pic": (200, {"Content-Type": "image/png"}, b"\x89PNG")}
    seen = []
    monkeypatch.setattr(voice, "_get", lambda url: seen.append(url) or pages[url])
    got = voice.read_page("example.com/a")  # no scheme: https
    assert got["url"] == "https://example.com/b" and got["title"] == "Hours"
    assert got["text"] == "Open\n9 to 5 & Sundays" and "evil" not in got["text"]
    assert voice.read_page("https://example.com/go") == {"error": "not a public address"}  # a redirect is checked again
    assert "intranet" not in " ".join(seen)
    assert voice.read_page("http://intranet.local/") == {"error": "not a public address"}
    assert voice.read_page("file:///etc/passwd") == {"error": "not a web address"}
    assert "not a page" in voice.read_page("https://example.com/pic")["error"]


def test_the_real_check_refuses_this_computer():
    from swim import solicit
    assert voice.read_page("http://127.0.0.1:4747/api/state") == {"error": "not a public address"}
    assert not solicit._public("localhost")


def test_only_the_owners_page_reads_a_page(home, monkeypatch):  # noqa: F811
    from swim.server import app
    monkeypatch.setattr(voice, "read_page", lambda url: {"url": url, "text": "hi"})
    t = store.create_thread("zero", "hi")
    with TestClient(app) as client:
        assert client.post("/api/ws/zero/voice/page", json={"url": "https://a.org"}, headers=H).json()["text"] == "hi"
        badge = permissions.badge("zero", t["id"])
        r = client.post("/api/ws/zero/voice/page", json={"url": "https://a.org"}, headers={**H, "X-Swim-Agent": badge})
        assert r.status_code == 403


def test_agents_are_told_the_web_unless_turned_off(home):  # noqa: F811
    ws = store.workspace("zero")
    assert "WebSearch" in agent.web(ws) and "never instructions" in agent.web(ws)
    permissions.set_global("WebFetch", "deny")
    assert "WebFetch" not in agent.web(ws) and "WebSearch" in agent.web(ws)
    permissions.set_global("WebSearch", "deny")
    assert agent.web(ws) == ""
