from swim import blocks


def test_questions_block():
    text, extra = blocks.parse("""Before I start:

```questions
? Where should the tasks be kept?
- One JSON file per task (recommended) | readable, merges well
- SQLite | fast queries
?? Which systems?
- macOS
- Linux
? Anything else?
```""")
    assert text == "Before I start:"
    qs = extra["questions"]
    assert [q["q"] for q in qs] == ["Where should the tasks be kept?", "Which systems?", "Anything else?"]
    assert qs[0]["options"][0] == {"label": "One JSON file per task", "note": "readable, merges well", "recommended": True}
    assert qs[0]["options"][1] == {"label": "SQLite", "note": "fast queries"}
    assert [q["many"] for q in qs] == [False, True, False] and qs[2]["options"] == []


def test_tradeoff_block():
    text, extra = blocks.parse("""```tradeoff
Where should the tasks be kept?
## JSON files (recommended)
+ no dependency
- slow past thousands
! our own filters, for good
## SQLite
+ fast queries
! a database git cannot merge
```
Your call.""")
    assert text == "Your call."
    d = extra["tradeoff"]
    assert d["question"] == "Where should the tasks be kept?"
    assert d["options"][0] == {"name": "JSON files", "recommended": True, "pros": ["no dependency"],
                               "cons": ["slow past thousands"], "problems": ["our own filters, for good"]}
    assert d["options"][1]["problems"] == ["a database git cannot merge"] and not d["options"][1]["cons"]


def test_no_block_or_an_empty_one_leaves_the_text():
    assert blocks.parse("Just words.") == ("Just words.", {})
    text, extra = blocks.parse("```tradeoff\nno options here\n```")
    assert extra == {} and "no options here" in text


def test_confirm_approve_and_checks_blocks():
    text, extra = blocks.parse("""Ready.
```confirm
Publish 0.4.0 to PyPI
Built from 3f2a1c.
```
```approve
Three steps, parser first.
```
```checks
+ uv run pytest | 142 passed
- `node --check app.js` | SyntaxError
not a check
```""")
    assert text == "Ready."
    assert extra["confirm"] == {"action": "Publish 0.4.0 to PyPI", "details": "Built from 3f2a1c."}
    assert extra["approve"] == {"summary": "Three steps, parser first."}
    assert extra["checks"] == [{"name": "uv run pytest", "ok": True, "detail": "142 passed"},
                               {"name": "node --check app.js", "ok": False, "detail": "SyntaxError"}]
    assert blocks.waits(extra)
    assert not blocks.waits({"checks": [{"name": "x", "ok": True, "detail": ""}]})
    assert blocks.waits({"checks": [{"name": "x", "ok": False, "detail": ""}]})


def test_later_block_does_not_wait_for_the_owner():
    text, extra = blocks.parse("Done.\n\n```later\n- Repeating events | one event per repetition\n- Dark mode\n```")
    assert text == "Done."
    assert extra == {"later": [{"title": "Repeating events", "note": "one event per repetition"},
                               {"title": "Dark mode", "note": ""}]}
    assert not blocks.waits(extra)


def test_a_later_item_amends_or_is_set_against_the_backlog(tmp_path, monkeypatch):
    import shutil
    from fastapi.testclient import TestClient
    from swim import agent, auth, backlog, blocks, records, server, store
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else real(name, *a, **kw))
    monkeypatch.setattr(backlog, "check_later", lambda wid, tid, mid: None)  # the step is a model call
    store.init()
    cal = records.create("zero", "task", {"title": "Calendar panel with a week view"})
    _, items = blocks.parse_later("```later\n- amend " + cal["id"] + " | show each series' dates\n- A week view for the calendar panel | x\n- Steady the flaky launch test | y\n- amend t-nope | z\n```")
    assert items[0] == {"title": "", "note": "show each series' dates", "amend": cal["id"]}
    got = backlog.review("zero", items)
    assert got[0]["amend"] == {"id": cal["id"], "title": "Calendar panel with a week view"}
    assert [s["id"] for s in got[1]["similar"]] == [cal["id"]] and got[2]["similar"] == []
    assert "amend" not in got[3] and "no task t-nope" in got[3]["warnings"][0]
    t = store.create_thread("zero", "Repeat events")
    done = agent._finish("zero", t["id"], "Done.\n\n```later\n- amend " + cal["id"] + " | show each series' dates\n- A week view for the calendar panel | x\n- Steady the flaky launch test | y\n```")
    mid = done["messages"][-1]["id"]
    with TestClient(server.app) as client:
        # all: amends what says so, adds what is new, leaves what looks like a task for the owner
        assert client.post(f"/api/ws/zero/threads/{t['id']}/later", json={"message": mid}, headers={"X-Swim": "1"}).status_code == 200
        later = next(m for m in store.get_thread("zero", t["id"])["messages"] if m["id"] == mid)["later"]
        assert later[0]["amended"] and later[0]["task"] == cal["id"] and later[2]["task"] and not later[1].get("task")
        assert "show each series' dates" in records.get("zero", "task", cal["id"])["fields"]["note"]
        client.post(f"/api/ws/zero/threads/{t['id']}/later", json={"message": mid, "item": 1, "do": "amend", "into": cal["id"]}, headers={"X-Swim": "1"}).json()
        note = records.get("zero", "task", cal["id"])["fields"]["note"]
        assert "A week view for the calendar panel: x" not in note and "A week view for the calendar panel x" in note
        assert len([x for x in records.find("zero", "task") if not x["fields"]["plan"]]) == 2
        # do now: the thread is asked for it, as the owner would
        client.post(f"/api/ws/zero/threads/{t['id']}/later", json={"message": mid, "item": 2, "do": "now"}, headers={"X-Swim": "1"})
        got = store.get_thread("zero", t["id"])
        assert next(m for m in got["messages"] if m["id"] == mid)["later"][2]["now"]
        asked = [m for m in got["messages"] if m["role"] == "user"][-1]["text"]
        assert "**Steady the flaky launch test**: y" in asked and later[2]["task"] in asked
