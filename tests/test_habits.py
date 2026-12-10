import shutil
import time

import pytest

from swim import agent, auth, clock, habits, records, store

H = {"X-Swim": "1"}
REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: store.get_thread(wid, tid))  # never a real agent
    store.init()
    return tmp_path


def habit(wid="zero", **kw):
    f = {"title": "H", "when": "task.created", "do": "tell", "what": "look", "on": True, **kw}
    return records.create(wid, "habit", f, by="you")


def test_only_the_owner_turns_a_habit_on(home):
    assert habit()["fields"]["on"]
    made = records.create("zero", "habit", {"title": "H", "when": "task.done", "do": "run", "what": "ls", "on": True}, by="Main")
    assert made["fields"]["on"] is False
    on = records.update("zero", "habit", made["id"], {"on": True}, by="Main")
    assert on["fields"]["on"] is False  # nor can an agent switch it on
    assert records.update("zero", "habit", made["id"], {"on": True}, by="you")["fields"]["on"]


def test_every_action_announced_can_be_a_habit(home):
    # an action habits announce but the record refuses is a habit the owner can never add (branch.pushed was)
    for when in habits.ACTIONS:
        assert habit(when=when)["fields"]["when"] == when


def test_a_habit_must_make_sense(home):
    for fields, why in [({"when": "lunch"}, "when"), ({"match": "("}, "not a pattern"), ({"do": "dance"}, "do")]:
        with pytest.raises(records.Refused, match=why):
            habit(**fields)


def test_a_task_set_off_a_tell_habit_and_match_filters(home):
    habit(when="task.created", match="^Buy")
    records.create("zero", "task", {"title": "Write the doc"})
    assert records.find("zero", "event") == []
    records.create("zero", "task", {"title": "Buy milk"})
    [e] = records.find("zero", "event")
    assert e["fields"]["title"] == "H" and "task.created" in e["fields"]["note"] and e["fields"]["owner"] == "you"


def test_done_and_blocked_fire_once_on_the_change(home):
    habit(when="task.done", title="done")
    habit(when="task.blocked", title="blocked")
    t = records.create("zero", "task", {"title": "x"})
    records.update("zero", "task", t["id"], {"status": "done"})
    records.update("zero", "task", t["id"], {"status": "done", "note": "again"})
    records.update("zero", "task", t["id"], {"status": "block"})
    assert sorted(e["fields"]["title"] for e in records.find("zero", "event")) == ["blocked", "done"]


def test_a_plans_steps_are_not_the_backlog(home):
    habit(when="task.created")
    t = store.create_thread("zero", "Go")
    records.set_plan("zero", t["id"], [{"title": "step", "status": "todo"}], by="Main")
    assert records.find("zero", "event") == []


def test_what_a_habit_does_sets_off_no_habit(home):
    habit(when="task.created", do="tell", title="one")
    habit(when="task.created", do="tell", title="two")  # both listen; a tell writes an event, not a task
    habit(when="event.due", do="tell", title="on due")
    records.create("zero", "task", {"title": "x"})
    assert clock.tick(records.when(time.strftime("%Y-%m-%dT%H:%M")).replace(second=59)) >= 0
    assert sorted(e["fields"]["title"] for e in records.find("zero", "event") if e["fields"]["title"] != "on due") == ["one", "two"]
    assert habits.happened("zero", "task.created", "x", by="Habit: one") == 0


def test_remind_is_read_once_on_the_next_turn(home):
    t = store.create_thread("zero", "Go")
    habit(when="thread.replied", do="remind", what="check the backlog", title="link")
    habits.happened("zero", "thread.replied", "hi", t["id"])
    th = store.get_thread("zero", t["id"])
    assert th["reminders"] == ["link: check the backlog"]
    text = habits.reminders("zero", t["id"], th)
    assert "check the backlog" in text and habits.reminders("zero", t["id"], th) == ""


def test_ask_gives_the_thread_a_message_and_a_turn(home, monkeypatch):
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append(tid))
    t = store.create_thread("zero", "Go")
    habit(when="thread.merged", do="ask", what="Run the tests.", title="tests")
    habits.happened("zero", "thread.merged", "Go", t["id"])
    for _ in range(40):
        if started:
            break
        time.sleep(0.05)
    assert started == [t["id"]]
    m = store.get_thread("zero", t["id"])["messages"][-1]
    assert m["who"].startswith(habits.WHO) and "Run the tests." in m["text"] and m["pending"]


def test_run_executes_the_command_with_no_model(home):
    habit(when="command.run", match=r"pip install", do="run", what="echo rehashed", title="rehash")
    assert habits.happened("zero", "command.run", "ls") == 0
    assert habits.happened("zero", "command.run", "pip install requests") == 1
    log = store.state_dir("zero") / "runs" / "habits.jsonl"
    for _ in range(60):
        if log.exists() and "rehashed" in log.read_text():
            break
        time.sleep(0.05)
    assert "rehashed" in log.read_text()


def test_a_habit_on_one_agent_and_one_that_is_off(home):
    t = store.create_thread("zero", "Go")
    habit(when="thread.replied", do="remind", agent="someone-else", what="x")
    habit(when="thread.replied", do="remind", on=False, what="y")
    habits.happened("zero", "thread.replied", "hi", t["id"])
    assert not store.get_thread("zero", t["id"]).get("reminders")


def test_a_command_is_reported_by_the_threads_own_agent_only(home):
    from fastapi.testclient import TestClient
    from swim import permissions, server
    t = store.create_thread("zero", "Go")
    habit(when="command.run", match="pip", do="remind", what="rehash", title="r")
    with TestClient(server.app) as c:
        path = f"/api/ws/zero/threads/{t['id']}/did"
        assert c.post(path, json={"tool": "Bash", "command": "pip install x"}, headers=H).status_code == 400  # not the owner's
        h = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        assert c.post(path, json={"tool": "Bash", "command": "pip install x"}, headers=h).json() == {"habits": 1}
    assert store.get_thread("zero", t["id"])["reminders"] == ["r: rehash"]


def test_agents_are_told_about_habits_and_how_to_propose_one(home):
    h = habit(when="task.done", do="tell", title="Celebrate")
    p = agent.system_prompt(store.workspace("zero"), 4747)
    assert "## Habits" in p and h["id"] in p and "When a task is done" in p
    assert "```habit" in p and "Never write the record yourself" in p and "records/habit" not in p


def test_an_agent_adds_events_freely_but_a_habit_record_is_asked(home, monkeypatch):
    from swim import gate
    monkeypatch.setenv("SWIM_URL", "http://127.0.0.1:4747")
    cmd = lambda kind: f"""curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' "$SWIM_URL/api/ws/zero/records/{kind}" -d '{{"fields": {{"title": "x"}}}}'"""
    assert not gate.risk("Bash", {"command": cmd("event")}, [])
    assert gate.risk("Bash", {"command": cmd("habit")}, [])  # a habit goes through the card
    answer = """curl -s -X POST -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' "$SWIM_URL/api/ws/zero/threads/t/habit" -d '{"message": 1, "item": 0, "do": "add"}'"""
    assert gate.risk("Bash", {"command": answer}, [])  # nor can it answer its own card


# ------------------------------------------------------------- the card: a proposed habit

PROPOSAL = {"title": "Rehash pyenv", "when": "command.run", "match": r"pip install", "do": "run", "what": "pyenv rehash"}


def test_a_habit_block_is_read_from_a_reply():
    from swim import blocks
    text, extra = blocks.parse("""I would make it a habit.

```habit
Rehash pyenv
when: command.run
match: \\bpip install\\b
do: run
what: pyenv rehash
and then
the shell
note: so new commands work
everywhere: true
```

```habit
Run tests
id: h-1
what: pytest
```""")
    assert text == "I would make it a habit."
    first, second = extra["habits"]
    assert first["title"] == "Rehash pyenv" and first["match"] == r"\bpip install\b" and first["everywhere"] is True
    assert first["what"] == "pyenv rehash\nand then\nthe shell" and first["note"] == "so new commands work"
    assert second == {"title": "Run tests", "id": "h-1", "what": "pytest"}  # only what it names
    assert not blocks.waits(extra)  # a proposal does not hold the thread


def test_a_new_habit_is_reviewed_before_the_owner_sees_it(home):
    r = habits.review("zero", PROPOSAL)
    assert r["problems"] == [] and r["warnings"] == [] and r["check"] == "pending" and r["id"] is None and r["state"] is None
    assert r["when_text"] == habits.ACTIONS["command.run"] and r["home"] == "zero"
    bad = habits.review("zero", {**PROPOSAL, "when": "lunch", "match": "("})
    assert bad["problems"] and bad["check"] == "skipped"
    assert "when" in bad["problems"][0] or any("when" in x for x in bad["problems"])


def test_a_habit_for_everywhere_is_kept_in_zero(home):
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    assert habits.review(lambi, {**PROPOSAL, "everywhere": True})["home"] == "zero"
    assert habits.review(lambi, PROPOSAL)["home"] == lambi


def test_what_a_habit_clashes_with_is_found_without_a_model(home):
    habit(title="Rehash", when="command.run", match="pip install", do="run", what="pyenv rehash")
    habit(title="Other run", when="command.run", match="pip install", do="run", what="echo other", on=True)
    texts = [w["text"] for w in habits.review("zero", PROPOSAL)["warnings"]]
    assert any("“Rehash” already does this" in x for x in texts) and any("“Other run” also runs a command" in x for x in texts)
    risky = habits.review("zero", {**PROPOSAL, "title": "Clean", "what": "rm -rf build"})
    assert any(w["source"] == "risk" for w in risky["warnings"])
    broad = habits.review("zero", {"title": "Ask", "when": "turn.ended", "do": "ask", "what": "Review it."})
    assert any(w["source"] == "cost" and "model turn" in w["text"] for w in broad["warnings"])
    assert not any(w["source"] == "cost" for w in habits.review("zero", {**broad, "match": "done"})["warnings"])
    lone = habits.review("zero", {**PROPOSAL, "agent": "nobody"})
    assert any(w["source"] == "agent" for w in lone["warnings"])


def test_a_change_to_a_habit_shows_what_changes(home):
    h = habit(title="Rehash", when="command.run", match="pip install", do="run", what="pyenv rehash")
    r = habits.review("zero", {"title": "Rehash", "id": h["id"], "match": "pipx install"})
    assert r["id"] == h["id"] and r["what"] == "pyenv rehash"  # what it does not name stays
    assert r["diff"] == [{"field": "Matching", "was": "pip install", "now": "pipx install"}]
    assert r["warnings"] == [] and r["problems"] == []  # not a clash with itself
    assert habits.review("zero", {"title": "Rehash", "id": h["id"]})["problems"] == ["It changes nothing."]
    assert "There is no habit h-nope" in habits.review("zero", {"title": "x", "id": "h-nope"})["problems"][0]
    assert habits.review("zero", {"title": "Rehash", "id": h["id"], "everywhere": True})["problems"]  # it cannot move


def test_adding_stores_the_habit_and_turns_it_on_only_on_the_owners_click(home):
    t = store.create_thread("zero", "Go")
    mid = store.add_message("zero", t["id"], "Main", "agent", "Proposal.", extra={"habits": [habits.review("zero", PROPOSAL)]})["messages"][-1]["id"]
    assert records.find("zero", "habit") == []  # nothing is stored by proposing
    got = habits.decide("zero", t["id"], mid, 0, "add")
    [r] = records.find("zero", "habit")
    assert r["fields"]["on"] is True and r["fields"]["what"] == "pyenv rehash" and r["created"]["by"] == "you"
    item = next(m for m in got["messages"] if m["id"] == mid)["habits"][0]
    assert item["state"] == "added" and item["habit"] == r["id"]
    with pytest.raises(ValueError, match="answered already"):
        habits.decide("zero", t["id"], mid, 0, "add")


def test_adding_a_change_updates_the_habit_and_dismissing_stores_nothing(home):
    h = habit(title="Rehash", when="command.run", match="pip install", do="run", what="pyenv rehash", on=False)
    t = store.create_thread("zero", "Go")
    change = habits.review("zero", {"title": "Rehash", "id": h["id"], "match": "pipx install"})
    assert change["off"] is True
    other = habits.review("zero", {**PROPOSAL, "title": "Another", "what": "echo hi"})
    mid = store.add_message("zero", t["id"], "Main", "agent", "Two.", extra={"habits": [change, other]})["messages"][-1]["id"]
    habits.decide("zero", t["id"], mid, 0, "add")
    r = records.get("zero", "habit", h["id"])
    assert r["fields"]["match"] == "pipx install" and r["fields"]["on"] is True and len(records.find("zero", "habit")) == 1
    habits.decide("zero", t["id"], mid, 1, "dismiss")
    assert len(records.find("zero", "habit")) == 1


def test_a_habit_that_does_not_fit_cannot_be_added(home):
    t = store.create_thread("zero", "Go")
    mid = store.add_message("zero", t["id"], "Main", "agent", "x.", extra={"habits": [habits.review("zero", {**PROPOSAL, "when": "lunch"})]})["messages"][-1]["id"]
    with pytest.raises(ValueError):
        habits.decide("zero", t["id"], mid, 0, "add")
    assert records.find("zero", "habit") == []


def test_an_agent_cannot_answer_its_own_card(home):
    from fastapi.testclient import TestClient
    from swim import permissions, server
    t = store.create_thread("zero", "Go")
    mid = store.add_message("zero", t["id"], "Main", "agent", "x.", extra={"habits": [habits.review("zero", PROPOSAL)]})["messages"][-1]["id"]
    body = {"message": mid, "item": 0, "do": "add"}
    with TestClient(server.app) as c:
        path = f"/api/ws/zero/threads/{t['id']}/habit"
        agent_h = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        assert c.post(path, json=body, headers=agent_h).status_code == 400
        assert records.find("zero", "habit") == []
        assert c.post(path, json=body, headers=H).status_code == 200
        assert c.post(path, json={**body, "do": "maybe"}, headers=H).status_code == 400
    assert len(records.find("zero", "habit")) == 1


def test_the_principles_are_read_in_the_background_and_the_card_fills_in(home, monkeypatch):
    store.write_doctrine("zero", "# Principles\n\n- Never run anything on a merge.\n")
    seen = {}

    def read(ws, proposal, principles, others):
        seen.update(principles=principles, others=others)
        return [{"source": "principle", "text": "“Never run anything on a merge” forbids it."}]
    monkeypatch.setattr(habits, "conflicts_with_principles", read)
    habit(title="On", when="thread.merged", do="ask", what="Run tests.")
    t = store.create_thread("zero", "Go")
    mid = store.add_message("zero", t["id"], "Main", "agent", "x.", extra={"habits": [habits.review("zero", {"title": "Run on merge", "when": "thread.merged", "do": "run", "what": "make test"})]})["messages"][-1]["id"]
    habits._check("zero", t["id"], mid)
    item = store.get_thread("zero", t["id"])["messages"][-1]["habits"][0]
    assert item["check"] == "done" and item["warnings"][-1]["source"] == "principle" and "forbids" in item["warnings"][-1]["text"]
    assert "Never run anything on a merge" in seen["principles"] and "Run tests." in seen["others"]


def test_a_failed_reading_of_the_principles_says_so(home, monkeypatch):
    def boom(*a):
        raise RuntimeError("no claude")
    monkeypatch.setattr(habits, "conflicts_with_principles", boom)
    t = store.create_thread("zero", "Go")
    mid = store.add_message("zero", t["id"], "Main", "agent", "x.", extra={"habits": [habits.review("zero", PROPOSAL)]})["messages"][-1]["id"]
    habits._check("zero", t["id"], mid)
    item = store.get_thread("zero", t["id"])["messages"][-1]["habits"][0]
    assert item["check"] == "unavailable" and item["state"] is None  # it can still be added


def test_a_reply_with_a_habit_block_makes_the_card_and_starts_the_check(home, monkeypatch):
    started = []
    monkeypatch.setattr(habits, "check_later", lambda wid, tid, mid: started.append((tid, mid)))
    t = store.create_thread("zero", "Go")
    done = agent._finish("zero", t["id"], "Here.\n\n```habit\nRehash pyenv\nwhen: command.run\nmatch: pip install\ndo: run\nwhat: pyenv rehash\n```")
    m = done["messages"][-1]
    assert m["text"] == "Here." and m["habits"][0]["title"] == "Rehash pyenv" and m["habits"][0]["check"] == "pending"
    assert started == [(t["id"], m["id"])] and not done["needs_you"]  # it does not hold the thread
    bare = agent._finish("zero", t["id"], "```habit\nRehash pyenv\nwhen: command.run\ndo: run\nwhat: pyenv rehash\n```")
    assert bare["messages"][-1]["text"] == "A habit to review."
