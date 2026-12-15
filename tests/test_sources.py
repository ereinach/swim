import shutil
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from swim import agent, auth, calls, noctambulist, people, portrait, rename, sources, store

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command: it would be a real, billed call
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    (tmp_path / "shop").mkdir()
    store.add_workspace(tmp_path / "shop", "Shop", wid="shop")
    return tmp_path


def _call(started=()):
    """A recorded call, as calls.look leaves it in Zero."""
    t = store.create_thread("zero", "Call: pricing", who="Granola")
    t = store.get_thread("zero", t["id"])
    t["messages"][0]["call"] = {"title": "Pricing with Jane", "date": "2026-11-11", "notes": "",
                                "chat": [{"who": "Me", "text": "Free or paid?"}, {"who": "Jane", "text": "Charge for the value."},
                                         {"who": "Me", "text": "And MCP?"}, {"who": "Jane", "text": "Later."}]}
    t["started"] = [{"workspace": w, "id": "x"} for w in started]
    store.save_thread(t)
    return t["id"]


def test_a_reference_names_a_passage_and_reads_only_it(home):
    tid = _call(started=["shop"])
    r = sources.ref("call", tid, part="2-3")
    assert r == f"swim:call/{tid}#2-3"
    got = sources.read("shop", r)
    assert got["title"] == "Call: Pricing with Jane" and got["date"] == "2026-11-11" and got["parts"] == 4
    assert got["text"] == "2. Jane: Charge for the value.\n\n3. Me: And MCP?"  # numbered as the pointer counts
    assert "1. Me: Free or paid?" in sources.read("zero", f"swim:call/{tid}")["text"]  # no part: the whole call
    assert sources.parse(f"swim:call/{tid}#3-2")[2] == (2, 3)
    with pytest.raises(sources.Unknown, match="none in 9-9"):
        sources.read("zero", f"swim:call/{tid}#9")
    with pytest.raises(sources.Unknown, match="not a source reference"):
        sources.read("zero", "call 12")


def test_a_workspace_reads_its_own_sources_and_the_calls_sent_to_it(home):
    sent, kept = _call(started=["shop"]), _call()
    assert sources.read("shop", f"swim:call/{sent}#1")
    with pytest.raises(sources.Unknown, match="not sent to this workspace"):
        sources.read("shop", f"swim:call/{kept}#1")
    t = store.create_thread("zero", "Plans")
    store.add_message("zero", t["id"], "Main", "agent", "We go web first.")
    with pytest.raises(sources.Unknown, match="not this workspace"):
        sources.read("shop", f"swim:thread/zero/{t['id']}#2")
    got = sources.read("zero", f"swim:thread/zero/{t['id']}#2")  # Zero reads every workspace's
    assert got["text"].startswith("2. Main (") and got["text"].endswith("We go web first.")
    assert got["open"] == {"workspace": "zero", "thread": t["id"]}


def test_a_queued_message_is_not_read_before_its_turn(home):
    t = store.create_thread("shop", "Demo")
    store.add_message("shop", t["id"], "Main", "agent", "Working on it.")
    store.add_message("shop", t["id"], "You", "user", "Then check the scans for tomorrow.", pending=True)
    got = sources.read("shop", f"swim:thread/shop/{t['id']}")
    assert "scans" not in got["text"] and got["text"].endswith(sources.QUEUED) and got["parts"] == 3


def test_a_document_is_read_whole_or_by_paragraph_and_broken_pointers_are_found(home):
    store.write_knowledge("shop", "vision.md", "# Vision\n\nWeb first.\n\nMCP later.")
    assert sources.read("shop", "swim:doc/shop/vision.md")["text"].startswith("# Vision")
    assert sources.read("shop", "swim:doc/shop/vision.md#3")["text"] == "3. MCP later."
    store.write_knowledge("shop", "index/pricing.md", "# Pricing\n\n- 2026-11-11 · call · free or paid → "
                          "[turns 1-2](swim:doc/shop/vision.md#2) and [gone](swim:doc/shop/old.md)")
    assert sources.cited(store.read_knowledge("shop", "index/pricing.md")) == ["swim:doc/shop/vision.md#2", "swim:doc/shop/old.md"]
    assert sources.broken("shop") == [("index/pricing.md", "swim:doc/shop/old.md", "there is no document old.md")]


def test_the_route_gives_the_passage_or_says_why_not(home):
    from swim.server import app
    tid = _call(started=["shop"])
    c = TestClient(app)
    r = c.get("/api/ws/shop/source", params={"ref": f"swim:call/{tid}#2"})
    assert r.status_code == 200 and r.json()["text"] == "2. Jane: Charge for the value."
    r = c.get("/api/ws/shop/source", params={"ref": "swim:call/nope#2"})
    assert r.status_code == 404 and "no call" in r.json()["detail"]
    assert c.get("/api/ws/shop/sources/broken").json() == []


def test_an_interaction_points_to_where_it_happened(home):
    tid = _call()
    p = people.create({"name": "Jane Park"})
    it = people.log([p["id"]], "pricing: free or paid", "2026-11-11", "call", cite=[f"swim:call/{tid}#2", "https://example.com/a"])
    assert it["cite"] == [f"swim:call/{tid}#2", "https://example.com/a"]
    with pytest.raises(ValueError, match="not a source reference"):
        people.log([p["id"]], "x", cite=["the call"])
    person, timeline = portrait.material(p["id"])  # what we know is written from the passages themselves
    assert "pricing: free or paid" in timeline and "from the source: 2. Jane: Charge for the value." in timeline


def test_renaming_a_workspace_moves_the_pointers_into_it(home):
    store.write_knowledge("zero", "index/shop.md", "- [it](swim:thread/shop/20261111-000000-abcd#2) [other](swim:thread/shopping/x)")
    store.write_knowledge("shop", "index/a.md", "- [it](swim:doc/shop/a.md)")
    p = people.create({"name": "Jane"})
    people.log([p["id"]], "x", cite=["swim:mail/shop/acc%3A1#1"])
    rename._move("shop", "store")
    assert store.read_knowledge("zero", "index/shop.md") == "- [it](swim:thread/store/20261111-000000-abcd#2) [other](swim:thread/shopping/x)"
    assert store.read_knowledge("shop", "index/a.md") == "- [it](swim:doc/store/a.md)"
    assert [i["cite"] for i in people.interactions()] == [["swim:mail/store/acc%3A1#1"]]


def test_the_call_brief_numbers_the_turns_and_asks_for_pointers(home):
    text = calls.brief({"title": "Pricing", "date": "2026-11-11", "notes": "", "transcript": "",
                        "chat": [{"who": "Me", "text": "Hi."}, {"who": "Jane", "text": "Hello."}]}, "Granola", "20261111-000000-abcd")
    assert "1. Me: Hi.\n\n2. Jane: Hello." in text
    assert "`swim:call/20261111-000000-abcd#12-18`" in text and "never what was said" in text


def test_each_night_only_what_came_in_is_sent_and_a_quiet_night_costs_nothing(home, monkeypatch):
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append((wid, tid)))
    at = lambda h, d=12: datetime(2026, 11, d, h, 0).astimezone()
    assert noctambulist.due("", at(10)) and not noctambulist.due(at(5).isoformat(), at(10)) and noctambulist.due(at(23, 11).isoformat(), at(10))

    t = store.create_thread("shop", "Pricing")
    store.add_message("shop", t["id"], "Main", "agent", "Web first.")
    store.write_knowledge("shop", "vision.md", "# Vision")
    tid = noctambulist.check("shop", 4747)
    assert started == [("shop", tid)] and store.get_thread("shop", tid)["title"] == "Noctambulist"
    first = store.get_thread("shop", tid)["messages"][-1]["text"]
    assert f"`swim:thread/shop/{t['id']}#1-2`" in first and "`swim:doc/shop/vision.md`" in first
    assert "### Once: what was written before pointers" in first

    store.update_thread("shop", tid, messages=[{**m, "pending": False} for m in store.get_thread("shop", tid)["messages"]])
    assert noctambulist.check("shop", 4747) is None and len(started) == 1  # nothing new: no turn

    later = (datetime.now().astimezone() + timedelta(seconds=2)).isoformat(timespec="seconds")
    monkeypatch.setattr(store, "now", lambda: later)
    store.add_message("shop", t["id"], "You", "user", "And MCP later.")
    assert noctambulist.check("shop", 4747) == tid and len(started) == 2  # the same thread, a new message
    night = store.get_thread("shop", tid)["messages"][-1]["text"]
    assert f"`swim:thread/shop/{t['id']}#3-3`" in night and "## Once" not in night and "vision.md" not in night
