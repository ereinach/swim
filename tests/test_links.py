import shutil

import pytest
from fastapi.testclient import TestClient

from swim import auth, links, noctambulist, people, permissions, records, rename, store

REAL_WHICH = shutil.which
H = {"X-Swim": "1"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    links._CACHE.clear()
    store.init()
    (tmp_path / "shop").mkdir()
    store.add_workspace(tmp_path / "shop", "Shop", wid="shop")
    (tmp_path / "farm").mkdir()
    store.add_workspace(tmp_path / "farm", "Farm", wid="farm")
    return tmp_path


def _call(started=()):
    """A recorded call, as calls.look leaves it in Zero, sent to these workspaces."""
    t = store.create_thread("zero", "Call: pricing", who="Granola")
    t = store.get_thread("zero", t["id"])
    t["messages"][0]["call"] = {"title": "Pricing with Jane", "date": "2026-12-02", "notes": "",
                                "chat": [{"who": "Me", "text": "Free or paid?"}, {"who": "Jane", "text": "Charge for the value."}]}
    t["started"] = [{"workspace": w, "id": "x"} for w in started]
    store.save_thread(t)
    return t["id"]


def _jane():
    return people.create({"name": "Jane Park", "emails": ["jane@example.com"]}, force=True)["id"]


# ------------------------------------------------------------------- addresses

def test_every_thing_has_an_address_and_old_pointers_still_read(home):
    assert links.parse("swim:task/shop/t-1a") == {"kind": "task", "ws": "shop", "id": "t-1a", "part": "", "base": "swim:task/shop/t-1a"}
    assert links.parse("swim:person/p-1a2b3c4d")["ws"] == ""
    assert links.parse("swim:call/abc#2-3") == {"kind": "call", "ws": "zero", "id": "abc", "part": "2-3", "base": "swim:call/abc"}
    assert links.parse("swim:doc/shop/index/pricing.md#4")["id"] == "index/pricing.md"
    assert links.norm("swarmy:thread/shop/t1#1-2") == "swim:thread/shop/t1#1-2"  # legacy-name
    m = links.uri("mail", "shop", "a/b c")
    assert m == "swim:mail/shop/a/b%20c" and links.parse(m)["id"] == "a/b c"
    assert links.parse("https://example.com/a#:~:text=price")["base"] == "https://example.com/a"
    for bad, why in [("swim:task/shop/t-1#2", "only a call"), ("swim:task/t-1", "<workspace>"), ("swim:nope/x", "not a Swim address"),
                     ("swim:person/a/b", "swim:person/<id>"), ("12", "not a Swim address")]:
        with pytest.raises(links.Unknown, match=why):
            links.parse(bad)
    assert links.mentioned("See swim:task/shop/t-1. Then [the call](swim:call/abc#1-2), and swim:task/shop/t-1 again.") == [
        "swim:task/shop/t-1", "swim:call/abc#1-2"]


# ------------------------------------------------------------------- refs and the gate

def test_refs_are_checked_by_the_gate_and_never_repeat_a_field(home):
    tid, pid = _call(["shop"]), _jane()
    goal = records.create("shop", "task", {"title": "First clients", "kind": "goal"})
    t = records.create("shop", "task", {"title": "Send Jane the grid", "parent": goal["id"], "refs": [
        {"href": f"swim:call/{tid}#2", "rel": "source", "title": "the price"},
        {"href": f"swim:person/{pid}", "rel": "about"},  # goes into people
        {"href": f"swim:task/shop/{goal['id']}", "rel": "related"},
        {"href": f"swim:call/{tid}#2", "rel": "source"}]}, by="Main")  # once
    f = t["fields"]
    assert f["people"] == [pid]
    assert [(x["rel"], x["href"], x["by"]) for x in f["refs"]] == [("source", f"swim:call/{tid}#2", "Main"),
                                                                  ("related", f"swim:task/shop/{goal['id']}", "Main")]
    assert f["refs"][0]["title"] == "the price" and f["refs"][0]["at"]
    for refs, why in [([{"href": "swim:task/shop/t-nope", "rel": "source"}], "there is no task"),
                      ([{"href": f"swim:call/{tid}", "rel": "settles"}], "comes from a field"),
                      ([{"href": f"swim:call/{tid}", "rel": "loves"}], "docs/LINKS.md"),
                      ([{"href": "swim:task/farm/t-1", "rel": "related"}], "not this workspace's"),
                      ([{"href": "call 12", "rel": "source"}], "not a Swim address"),
                      ([{"href": f"swim:task/shop/{t['id']}", "rel": "related"}], "itself")]:
        with pytest.raises(records.Refused, match=why):
            records.update("shop", "task", t["id"], {"refs": refs})
    # a ref the parent field already says is dropped
    again = records.update("shop", "task", t["id"], {"refs": [{"href": f"swim:task/shop/{goal['id']}", "rel": "related"}]})
    assert len(again["fields"]["refs"]) == 1
    # what a ref points to may go: the ref stays, and editing the record is not refused for it
    other = records.create("shop", "task", {"title": "Temp"})
    t = records.update("shop", "task", t["id"], {"refs": [{"href": f"swim:task/shop/{other['id']}", "rel": "related"}]})
    records.remove("shop", "task", other["id"])
    assert records.update("shop", "task", t["id"], {"title": "Send Jane the pricing grid"})["fields"]["refs"]
    assert ("task " + t["id"] + " (Send Jane the pricing grid)", f"swim:task/shop/{other['id']}", f"there is no task {other['id']}") in links.broken("shop")


def test_old_records_read_with_no_refs(home):
    r = records.create("shop", "task", {"title": "Old"})
    p = store.state_dir("shop") / "records" / "task" / f"{r['id']}.json"
    d = store.read_json(p)
    del d["fields"]["refs"]
    store.write_json(p, d)
    assert records.get("shop", "task", r["id"])["fields"]["refs"] == []


def test_a_person_holds_refs_too(home):
    pid, tid = _jane(), _call(["shop"])
    p = people.update(pid, {"refs": [{"href": f"swim:call/{tid}#1-2", "rel": "source", "title": "met"}], "by": "Main"})
    assert p["refs"][0]["href"] == f"swim:call/{tid}#1-2" and p["refs"][0]["by"] == "Main"
    with pytest.raises(ValueError, match="there is no task"):
        people.update(pid, {"refs": [{"href": "swim:task/shop/t-zz", "rel": "related"}]})


# ------------------------------------------------------------------- the lookup

def test_the_walk_from_a_task_to_the_call_to_the_person(home):
    tid, pid = _call(["shop"]), _jane()
    people.log([pid], "pricing: free or paid", "2026-12-02", "call", "shop", cite=[f"swim:call/{tid}#1-2"])
    goal = records.create("shop", "task", {"title": "First paying clients", "kind": "goal"})
    t = records.create("shop", "task", {"title": "Send Jane the pricing grid", "parent": goal["id"], "people": [pid],
                                         "refs": [{"href": f"swim:call/{tid}#2", "rel": "source", "title": "Call: Pricing with Jane"}]}, by="Main")
    inv = records.create("shop", "invoice", {"title": "Pricing grid", "issued": "2026-12-08", "subtotal": 100000, "task": t["id"]})
    store.write_knowledge("shop", "index/pricing.md", f"# Pricing\n\n- 2026-12-02 · call with Jane · free or paid → [turns 1-2](swim:call/{tid}#1-2)\n")

    task = links.lookup("shop", f"swim:task/shop/{t['id']}")
    assert task["title"] == "Send Jane the pricing grid" and task["kind"] == "task"
    out = {(x["rel"], x["href"]): x for x in task["out"]}
    assert out[("source", f"swim:call/{tid}#2")]["title"] == "Call: Pricing with Jane"
    assert out[("about", f"swim:person/{pid}")]["title"] == "Jane Park"
    assert out[("part-of", f"swim:task/shop/{goal['id']}")]["title"] == "First paying clients"
    assert [(x["rel"], x["as"], x["href"]) for x in task["in"]] == [("tracked-by", "tracks", f"swim:invoice/shop/{inv['id']}")]

    call = links.lookup("shop", f"swim:call/{tid}")
    assert call["title"] == "Call: Pricing with Jane"
    came = {(x["rel"], x["href"]) for x in call["in"]}
    assert ("source", f"swim:task/shop/{t['id']}") in came
    assert {(x["rel"], x["href"]) for x in call["out"]} >= {("with", f"swim:person/{pid}"), ("about", "swim:doc/shop/index/pricing.md")}

    jane = links.lookup("shop", f"swim:person/{pid}")
    came = {(x["rel"], x["href"]): x for x in jane["in"]}
    assert came[("with", f"swim:call/{tid}#1-2")]["title"] == "pricing: free or paid"
    assert ("about", f"swim:task/shop/{t['id']}") in came
    assert links.lookup("shop", f"swim:person/{pid}", rel="with", way="in")["out"] == []


def test_a_workspace_sees_only_its_own_and_zero_sees_all(home):
    sent, kept = _call(["shop"]), _call()
    pid = _jane()
    records.create("farm", "task", {"title": "Farm work", "people": [pid]})
    records.create("shop", "task", {"title": "Shop work", "people": [pid]})
    with pytest.raises(links.Unknown, match="not this workspace's"):
        links.lookup("shop", f"swim:call/{kept}")
    assert links.lookup("shop", f"swim:call/{sent}")
    with pytest.raises(links.Unknown, match="not this workspace's"):
        links.lookup("shop", "swim:task/farm/t-1")
    titles = lambda wid: sorted(x["title"] for x in links.lookup(wid, f"swim:person/{pid}")["in"])
    assert titles("shop") == ["Shop work"] and titles("zero") == ["Farm work", "Shop work"]


def test_a_thread_started_from_a_call_comes_from_that_call(home):
    tid = _call()
    t = store.create_thread("shop", "Pricing follow-up", origin=tid)
    got = links.lookup("shop", f"swim:thread/shop/{t['id']}")
    assert [(x["rel"], x["href"]) for x in got["out"]] == [("source", f"swim:call/{tid}")]


def test_the_index_reads_again_only_what_changed(home, monkeypatch):
    r = records.create("shop", "task", {"title": "One"})
    links.lookup("shop", f"swim:task/shop/{r['id']}")
    monkeypatch.setattr(store, "RACY", -1)  # every file counts as settled: kept at once
    links.lookup("shop", f"swim:task/shop/{r['id']}")
    kept = store.state_dir("shop") / "runs" / "links.json"
    assert kept.exists()
    reads = []
    real = links._read
    monkeypatch.setattr(links, "_read", lambda p, how: reads.append(p.name) or real(p, how))
    links._CACHE.clear()  # as after a restart: read back from runs/links.json
    links.lookup("shop", f"swim:task/shop/{r['id']}")
    assert reads == []
    s = records.create("shop", "task", {"title": "Two", "blocked_by": [r["id"]]})
    got = links.lookup("shop", f"swim:task/shop/{r['id']}")
    assert reads == [f"{s['id']}.json"]
    assert [(x["rel"], x["as"]) for x in got["in"]] == [("waits-on", "unblocks")]
    records.remove("shop", "task", s["id"])
    assert links.lookup("shop", f"swim:task/shop/{r['id']}")["in"] == []


def test_the_route_answers_an_agent_in_its_own_workspace(home):
    from swim import server
    r = records.create("shop", "task", {"title": "One"})
    badge = permissions.badge("farm", "t1")
    with TestClient(server.app) as c:
        got = c.get("/api/ws/shop/links", params={"of": f"swim:task/shop/{r['id']}"}, headers=H)
        assert got.status_code == 200 and got.json()["title"] == "One"
        assert c.get("/api/ws/shop/links", params={"of": "nope"}, headers=H).status_code == 404
        assert c.get("/api/ws/shop/links", params={"of": f"swim:task/shop/{r['id']}", "rel": "x"}, headers=H).status_code == 400
        assert c.get("/api/ws/shop/links", params={"of": f"swim:task/shop/{r['id']}"}, headers={**H, "X-Swim-Agent": badge}).status_code == 403
        assert c.get("/api/links/rels", headers=H).json()["writable"] == ["source", "about", "mentions", "related"]


# ------------------------------------------------------------------- rename and the night

def test_a_renamed_workspace_renames_the_addresses_in_refs(home):
    tid = _call(["shop"])
    pid = _jane()
    a = records.create("shop", "task", {"title": "A"})
    b = records.create("shop", "task", {"title": "B", "refs": [{"href": f"swim:task/shop/{a['id']}", "rel": "related"},
                                                               {"href": f"swim:call/{tid}", "rel": "source"}]})
    z = records.create("zero", "task", {"title": "Z", "refs": [{"href": f"swim:task/shop/{a['id']}", "rel": "related"}]})
    people.update(pid, {"refs": [{"href": f"swim:task/shop/{a['id']}", "rel": "related"}]})
    rename.ask("shop", "store")
    rename.apply()
    assert [x["href"] for x in records.get("store", "task", b["id"])["fields"]["refs"]] == [f"swim:task/store/{a['id']}", f"swim:call/{tid}"]
    assert records.get("zero", "task", z["id"])["fields"]["refs"][0]["href"] == f"swim:task/store/{a['id']}"
    assert people.get(pid)["refs"][0]["href"] == f"swim:task/store/{a['id']}"
    assert links.lookup("store", f"swim:task/store/{a['id']}")["in"][0]["href"] == f"swim:task/store/{b['id']}"


def test_noctambulist_is_told_the_refs_that_lead_nowhere(home):
    a = records.create("shop", "task", {"title": "A"})
    b = records.create("shop", "task", {"title": "B", "refs": [{"href": f"swim:task/shop/{a['id']}", "rel": "related"}]})
    records.remove("shop", "task", a["id"])
    gone = links.broken("shop")
    assert gone == [(f"task {b['id']} (B)", f"swim:task/shop/{a['id']}", f"there is no task {a['id']}")]
    text = noctambulist.brief("shop", {"threads": [], "docs": [], "uploads": [], "more": 0}, gone, False, "2026-12-09")
    assert "refs that lead nowhere" in text and f"swim:task/shop/{a['id']}" in text
