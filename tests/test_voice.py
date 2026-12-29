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
    assert {f["name"] for f in setup["tools"][0]["functionDeclarations"]} == {"ask_agent", "follow_ups", "look_up", "briefing", "read_thread", "read_page", "show",
                                                                                       "find_thread", "tasks", "my_day", "read_source",
                                                                                       "calendar", "calendar_edit", "find_mail", "read_mail", "answer_approval"}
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


def test_ask_agent_sends_the_owners_own_words_cleaned_not_the_voice_models(home):  # noqa: F811
    from swim.server import app
    t = store.create_thread("zero", "hi")
    words = (" Euh, alors je je voudrais que tu, hum, regardes la page de prix. Elle fait trop vendeuse, en fait,"
             " je veux quelque chose de plus calme, mais pas froid.")
    with TestClient(app) as client:
        r = client.post(f"/api/ws/zero/threads/{t['id']}/voice/ask", json={"text": "Rends la page de prix plus calme", "said": words}, headers=H).json()
    m = store.get_thread("zero", t["id"])["messages"][r["sent"] - 1]
    assert m["text"] == ("Alors je voudrais que tu regardes la page de prix. Elle fait trop vendeuse, en fait, "
                         "je veux quelque chose de plus calme, mais pas froid.")
    assert m["brief"] == "Rends la page de prix plus calme"
    said = agent._said("zero", m)
    assert "Rends la page de prix plus calme" in said and said.endswith("mais pas froid.")
    # nothing transcribed: the voice model's words are all there is
    assert voice.spoken(" ", "Run the tests") == ("Run the tests", "")
    assert voice.clean(" Um so I want, uh, the the pricing page calmer.") == "So I want the pricing page calmer."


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
    assert "agent (Kestrely)" in rules and "Kestrely: Hello." in rules and "Never mention Kestrely" in rules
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


# ------------------------------------------------------------------ calendars and mail (voiceapps.py)

from datetime import date, datetime  # noqa: E402

from swim import calendars, composio, mail, mailboxes, voiceapps  # noqa: E402
from test_mail import acme, box  # noqa: E402,F401  (fixtures)

DAY = date.today()  # read once: every test reads this day, never "today", so a run that crosses midnight passes
WROTE = []


def _at(h):
    return datetime.combine(DAY, datetime.min.time()).replace(hour=h).astimezone().isoformat()


STANDUP = {"id": "s1", "iCalUID": "s1@g", "summary": "Standup", "start": {"dateTime": _at(14)}, "end": {"dateTime": _at(15)},
           "attendees": [{"email": "sam@work.com", "displayName": "Sam"}, {"email": "me@work.com", "self": True}]}


def _gcal(slug, acc, args):
    """Two accounts of the owner's, each also seeing Sam's calendar, read only; the standup on both calendars."""
    if slug in ("GOOGLECALENDAR_CREATE_EVENT", "GOOGLECALENDAR_PATCH_EVENT", "GOOGLECALENDAR_DELETE_EVENT"):
        WROTE.append((slug, acc, args))
        return {"response_data": {"id": "n1"}}
    if slug == "GOOGLECALENDAR_LIST_CALENDARS":
        own = {"ca_1": "me@work.com", "ca_2": "me@home.com", "ca_3": "me@work.com"}[acc]
        return {"calendars": [{"id": own, "summary": own, "primary": True, "accessRole": "owner"},
                              {"id": "sam@work.com", "summary": "Sam", "accessRole": "reader"}]}
    if args["calendarId"] == "sam@work.com":
        return {"items": [{"id": "g1", "iCalUID": "g1@g", "summary": "Dentist", "start": {"dateTime": _at(9)}, "end": {"dateTime": _at(10)}},
                          STANDUP]}
    return {"items": [STANDUP] if args["calendarId"] == "me@work.com" else []}


@pytest.fixture
def gcal(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mailboxes, "_run", _gcal)
    monkeypatch.setattr(calendars, "refresh", lambda accs, force=False: False)
    calendars._live.clear()
    voiceapps._seen.clear()
    accounts = [{"id": "ca_1", "app": "googlecalendar", "alias": "@work", "name": "", "status": "ACTIVE"},
                {"id": "ca_2", "app": "googlecalendar", "alias": "@home", "name": "", "status": "ACTIVE"}]
    monkeypatch.setattr(composio, "public", lambda: {"key": True, "user": "u", "accounts": accounts, "seen": ""})
    for a in ("ca_1", "ca_2"):
        calendars.fetch(a)
    WROTE.clear()
    return store.create_thread("zero", "hi")


def test_the_voice_reads_the_day_once_per_event_and_says_whose_calendar(gcal):
    got = voiceapps.calendar("zero", DAY.isoformat())
    ev = {e["title"]: e for e in got["events"]}
    assert [e["title"] for e in got["events"]] == ["Dentist", "Standup"]  # seen through four calendars, each once
    assert ev["Standup"]["on"] == "your @work calendar" and ev["Standup"]["can_edit"]  # the owner's own copy speaks
    assert any("not yours" in x for x in ev["Standup"]["also_on"]) and ev["Standup"]["guests"] == ["Sam"]
    assert ev["Dentist"]["on"] == "Sam (shared with you, not yours)" and not ev["Dentist"]["can_edit"]
    assert ev["Standup"]["start"] == f"{DAY.isoformat()}T14:00"  # local time


def test_a_calendar_edit_waits_for_the_owners_word(gcal):
    from swim.server import app
    tid = gcal["id"]
    sid = next(e["id"] for e in voiceapps.calendar("zero", DAY.isoformat())["events"] if e["title"] == "Standup")
    plan = voiceapps.calendar_edit("zero", tid, "move", sid, start=f"{DAY.isoformat()}T16:00")
    assert plan["approval"].startswith("cal-") and plan["word"] in voice.WORDS
    assert "14:00 to 15:00" in plan["will"] and "16:00 to 17:00" in plan["will"] and "Sam will not be told" in plan["will"]
    assert WROTE == []  # nothing done on the voice model's say-so
    badge = {**H, "X-Swim-Agent": permissions.badge("zero", tid)}
    with TestClient(app) as client:
        assert client.post("/api/ws/zero/voice/calendar", json={}, headers=badge).status_code == 403
        assert client.post(f"/api/ws/zero/threads/{tid}/voice/calendar", json={"do": "cancel", "event": sid}, headers=badge).status_code == 403
        url = f"/api/ws/zero/threads/{tid}/voice/approvals/{plan['approval']}"
        assert client.post(url, json={"transcript": "yes, do it"}, headers=H).json()["decision"] == "wait"
        assert WROTE == []
        assert client.post(url, json={"transcript": f"ok {plan['word']}"}, headers=H).json()["decision"] == "allow"
        assert client.post(url, json={"transcript": plan["word"]}, headers=H).json()["decision"] == "gone"  # once
    slug, acc, a = WROTE[-1]
    assert slug == "GOOGLECALENDAR_PATCH_EVENT" and acc == "ca_1" and a["calendar_id"] == "me@work.com" and a["event_id"] == "s1"
    assert a["start_time"].startswith(f"{DAY.isoformat()}T16:00") and a["end_time"].startswith(f"{DAY.isoformat()}T17:00")
    assert a["send_updates"] == "none"


def test_a_calendar_edit_is_checked_before_it_is_put_to_the_owner(gcal):
    tid = gcal["id"]
    dentist = next(e["id"] for e in voiceapps.calendar("zero", DAY.isoformat())["events"] if e["title"] == "Dentist")
    with pytest.raises(ValueError, match="read-only"):
        voiceapps.calendar_edit("zero", tid, "cancel", dentist)  # Sam's: not the owner's to change
    with pytest.raises(ValueError, match="Say which calendar"):
        voiceapps.calendar_edit("zero", tid, "create", title="Lunch", start=f"{DAY.isoformat()}T12:00")  # two accounts
    plan = voiceapps.calendar_edit("zero", tid, "create", title="Lunch", start=f"{DAY.isoformat()}T12:00", calendar="home")
    assert "your @home calendar" in plan["will"]
    assert voice.heard("zero", tid, plan["approval"], plan["word"])["decision"] == "allow"
    slug, acc, a = WROTE[-1]
    assert slug == "GOOGLECALENDAR_CREATE_EVENT" and acc == "ca_2" and a["summary"] == "Lunch" and a["calendar_id"] == "me@home.com"
    other = store.create_thread("zero", "other")
    plan = voiceapps.calendar_edit("zero", tid, "cancel", next(k for k, e in voiceapps._seen.items() if e["eid"] == "s1"))
    assert voice.heard("zero", other["id"], plan["approval"], plan["word"])["decision"] == "gone"  # another thread's word


def test_one_calendar_reached_through_two_accounts_is_one_to_write_on(gcal, monkeypatch):
    """The same account connected twice: its calendar named is that calendar, not "more than one"."""
    accounts = composio.public()["accounts"] + [{"id": "ca_3", "app": "googlecalendar", "alias": "", "name": "me@work.com", "status": "ACTIVE"}]
    monkeypatch.setattr(composio, "public", lambda: {"key": True, "user": "u", "accounts": accounts, "seen": ""})
    calendars.fetch("ca_3")
    plan = voiceapps.calendar_edit("zero", gcal["id"], "create", title="Call", start=f"{DAY.isoformat()}T13:00", calendar="work")
    assert plan["approval"].startswith("cal-")
    with pytest.raises(ValueError, match="more than one calendar"):  # two calendars named alike stay a question
        voiceapps.calendar_edit("zero", gcal["id"], "create", title="Call", start=f"{DAY.isoformat()}T13:00", calendar="me")


def test_the_voice_finds_and_reads_mail_without_touching_the_mailbox(box):  # noqa: F811
    mail.sync("zero")
    box.clear()
    got = voiceapps.find_mail("zero", "ada contract")
    assert [r["subject"] for r in got["found"]] == ["Contract"] and got["found"][0]["mailbox"] == "work"
    assert len(voiceapps.find_mail("zero")["found"]) == 5
    assert voiceapps.find_mail("zero", "nobody wrote this")["found"] == []
    read = voiceapps.read_mail("zero", got["found"][0]["key"])
    assert read["subject"] == "Contract" and read["messages"][0]["text"] == "Hello" and read["messages"][0]["files"] == ["a.pdf"]
    assert box == []  # nothing asked of the mailbox: no fetch, nothing marked read, no label
    assert "error" in voiceapps.read_mail("zero", "nope")


def test_a_project_reads_only_the_mail_its_inbox_shows(acme):  # noqa: F811
    mail.sync(acme)
    shown = {r["key"] for r in mail.inbox(acme)}
    found = {r["key"] for r in voiceapps.find_mail(acme)["found"]}
    assert found == shown and not voiceapps.find_mail(acme, "bank")["found"]


# ---------------------------------------------------------------- fluid: the voice answers itself

def test_the_voice_never_announces_a_hand_off(home):  # noqa: F811
    """The owner wants answers, not "I'm asking Swimmy": the instructions forbid the narration they used to ask for."""
    t = store.create_thread("zero", "hi")
    rules = voice.instructions("zero", store.get_thread("zero", t["id"]))
    assert "Say you passed it on" not in rules and "is running the tests" not in rules
    assert "Never mention Zero" in rules and '"passing it on"' in rules  # named only to be forbidden
    assert "find_thread" in rules and "my_day" in rules and "read_source" in rules
    ask = next(x for x in voice.tools("Zero") if x["name"] == "ask_agent")
    assert "never mentioned to the owner" in ask["description"]
    assert "own answer" in voice.ASK  # the agent writes its reply as the answer itself


def _two_projects(home):  # noqa: F811
    k = store.add_workspace(str(home / "kestrel"), "Kestrel")
    o = store.add_workspace(str(home / "osprey"), "Osprey")
    a = store.create_thread(k["id"], "Write the pricing page")
    store.add_message(k["id"], a["id"], "Main", "agent", "Three tiers drafted; the top one at 49 a month.")
    b = store.create_thread(o["id"], "Fix the login bug")
    store.add_message(o["id"], b["id"], "Main", "agent", "Safari drops the cookie; patched.")
    return k["id"], o["id"], a, b


def test_find_thread_reads_titles_and_messages_within_reach(home):  # noqa: F811
    k, o, a, b = _two_projects(home)
    by_title = voice.find_threads("zero", "pricing page")
    assert by_title[0]["ref"] == f"swim:thread/{k}/{a['id']}" and by_title[0]["project"] == "Kestrel"
    by_words = voice.find_threads("zero", "safari cookie")  # words said in it, not in its title
    assert by_words[0]["ref"] == f"swim:thread/{o}/{b['id']}" and "patched" in by_words[0]["last"]
    assert voice.find_threads(o, "pricing") == []  # Osprey's voice sees Osprey only
    assert voice.find_threads(k, "pricing")[0]["title"] == "Write the pricing page"
    assert voice.read_thread("zero", "safari cookie")["project"] == "Osprey"  # read_thread finds by messages too
    long = store.create_thread(k, "pricing notes")
    store.add_message(k, long["id"], "Main", "agent", "pricing " + "x" * 2000)
    assert all(len(f["last"]) <= 300 for f in voice.find_threads("zero", "pricing"))


def test_tasks_reads_a_backlog_within_reach_clipped(home, monkeypatch):  # noqa: F811
    from swim import records
    k, o, a, b = _two_projects(home)
    g = records.create(k, "task", {"title": "Launch the pricing page", "kind": "goal"}, "you")
    records.create(k, "task", {"title": "Pick the top price", "parent": g["id"], "due": "2027-01-05", "owner": "you",
                               "note": "Between 39 and 49."}, "you")
    records.create(k, "task", {"title": "Old idea", "status": "done"}, "you")
    records.create(o, "task", {"title": "Ship the Safari patch"}, "you")
    text = voice.tasks("zero")["text"]
    assert "## Kestrel" in text and "## Osprey" in text and "Old idea" not in text
    assert "Pick the top price (task, todo, due 2027-01-05, the owner's, under: Launch the pricing page)" in text
    assert "Old idea" in voice.tasks("zero", "kestrel", done=True)["text"]
    assert "Osprey" not in voice.tasks("zero", "Kestrel")["text"]
    assert "Safari" not in voice.tasks(k)["text"]  # Kestrel's voice: Kestrel's backlog only
    with pytest.raises(ValueError):
        voice.tasks(k, "Osprey")
    assert "top price" in voice.tasks("zero", query="39")["text"] and "Safari" not in voice.tasks("zero", query="39")["text"]
    monkeypatch.setattr(voice, "TASKS_MAX", 60)
    assert len(voice.tasks("zero")["text"]) <= 60


def test_my_day_shows_only_what_the_workspace_reaches(home, monkeypatch):  # noqa: F811
    from swim import day
    k, o, a, b = _two_projects(home)
    v = {"date": "2026-12-23", "review": None, "checkins": [{"at": "2026-12-23T10:55", "text": "on track"}],
         "goals": [{"text": "Price the top tier", "workspace": k, "name": "Kestrel", "done": False, "seen": ["task open"]},
                   {"text": "Patch Safari", "workspace": o, "name": "Osprey", "done": True, "seen": []}],
         "week": {"goals": [{"text": "Launch Kestrel", "workspace": k, "done": False}]},
         "unfinished": [{"line": "Call the printer", "workspace": o, "from": "2026-12-20"}]}
    monkeypatch.setattr(day, "view", lambda now=None: v)
    all_ = voice.my_day("zero")["text"]
    assert "[ ] Price the top tier (Kestrel)" in all_ and "[x] Patch Safari" in all_ and "Launch Kestrel" in all_
    assert "Call the printer" in all_ and "on track" in all_
    mine = voice.my_day(k)["text"]
    assert "Price the top tier" in mine and "Patch Safari" not in mine and "printer" not in mine and "on track" not in mine
    monkeypatch.setattr(voice, "DAY_MAX", 40)
    assert len(voice.my_day("zero")["text"]) <= 40


def test_look_up_and_read_source_keep_to_reach(home, monkeypatch):  # noqa: F811
    k, o, a, b = _two_projects(home)
    kb = store.state_dir(k) / "knowledge"
    kb.mkdir(exist_ok=True)
    (kb / "pricing.md").write_text("# Pricing\n\nThe top tier is 49 a month.\n\n" + "More. " * 3000)
    found = voice.look_up("zero", "top tier")
    assert found[0]["where"] == "Kestrel: knowledge/pricing.md" and found[0]["ref"] == f"swim:doc/{k}/pricing.md"
    assert voice.look_up(o, "top tier") == []  # Osprey does not see Kestrel's knowledge
    assert voice.look_up(k, "top tier")[0]["where"] == "knowledge/pricing.md"
    got = voice.read_source("zero", f"swim:doc/{k}/pricing.md")
    assert "49 a month" in got["text"] and len(got["text"]) <= voice.SOURCE_MAX
    assert "error" in voice.read_source(o, f"swim:doc/{k}/pricing.md")
    assert "error" in voice.read_source(o, "nonsense")
    t = voice.read_source(k, f"swim:thread/{k}/{a['id']}#2")
    assert "49 a month" in t["text"]


def test_the_new_reads_are_the_owners_routes(home):  # noqa: F811
    from swim.server import app
    k, o, a, b = _two_projects(home)
    t = store.create_thread(o, "hi")
    agent_h = {**H, "X-Swim-Agent": permissions.badge(o, t["id"])}
    with TestClient(app) as client:
        assert client.post("/api/ws/zero/voice/threads", json={"query": "pricing"}, headers=H).json()["found"][0]["project"] == "Kestrel"
        assert "Pricing" not in str(client.post(f"/api/ws/{o}/voice/threads", json={"query": "pricing"}, headers=H).json()["found"])
        assert "error" in client.post(f"/api/ws/{o}/voice/tasks", json={"workspace": "Kestrel"}, headers=H).json()
        assert "text" in client.post("/api/ws/zero/voice/day", headers=H).json()
        assert "error" in client.post(f"/api/ws/{o}/voice/source", json={"ref": f"swim:thread/{k}/{a['id']}"}, headers=H).json()
        for path, body in (("threads", {"query": "x"}), ("tasks", {}), ("day", None), ("source", {"ref": "x"})):
            assert client.post(f"/api/ws/{o}/voice/{path}", json=body, headers=agent_h).status_code == 403
