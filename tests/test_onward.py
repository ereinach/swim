"""Onward: an agent carries its plan out turn after turn, and what stops it (onward.py)."""
from swim import agent, budget, onward, settings, store, waitline
from test_swim import _wait_idle, fake_claude, home  # noqa: F401  (fixtures)

PLAN = "```plan\n- [x] Page 1\n- [{b}] Page 2\n- [{c}] Page 3\n- [{d}] Redirect\n```"
OK = "\n\n```checks\n+ curl page | 200\n```"


def turn(tid, reply, wid="zero"):
    """One turn of the agent: what waits is sent, then it replies. The thread once the turn ended."""
    t = store.get_thread(wid, tid)
    sent = [i for i, m in enumerate(t["messages"]) if m.get("pending")]
    for i in sent:
        t["messages"][i].pop("pending")
    t["run"] = {"sent": sent}
    store.save_thread(t)
    agent._finish(wid, tid, reply)
    return store.get_thread(wid, tid)


def plan(b=" ", c=" ", d=" "):
    return PLAN.format(b=b, c=c, d=d)


def test_carries_on_until_the_plan_is_done(home):
    tid = store.create_thread("zero", "Write the pages")["id"]
    t = turn(tid, "Page 1 is out." + plan())
    last = t["messages"][-1]
    assert last["pending"] and last["onward"] == {"n": 1, "of": 10, "fix": False} and "carry on" in last["text"]
    assert not t["needs_you"] and waitline.automated([last]) and onward.mine([last])
    t = turn(tid, "Page 2 is out." + plan("x") + OK)
    assert t["messages"][-1]["onward"]["n"] == 2
    t = turn(tid, "Page 3 and the redirect." + plan("x", "x", "x") + OK)  # nothing left to do: it ends there
    assert t["messages"][-1]["role"] == "agent" and not t["needs_you"] and not t.get("onward")


def test_a_blocked_step_waits_without_holding_the_others(home):
    tid = store.create_thread("zero", "Write the pages")["id"]
    t = turn(tid, "Page 1 is out; the redirect is yours." + plan(d="!"))
    assert t["messages"][-1].get("onward") and "1 blocked" in t["messages"][-1]["text"]
    t = turn(tid, "Done." + plan("x", "x", "!") + OK)  # only the owner's step is left
    assert t["messages"][-1]["role"] == "agent" and t["needs_you"] and t["why"] == "blocked"


def test_a_card_or_a_goal_met_stops_it(home):
    tid = store.create_thread("zero", "Write the pages")["id"]
    t = turn(tid, "Which tone?" + plan() + "\n\n```questions\n? Which tone?\n- Formal\n- Plain\n```")
    assert t["messages"][-1]["role"] == "agent" and t["needs_you"] and t["why"] == "reply"
    tid = store.create_thread("zero", "Write the pages")["id"]
    t = turn(tid, "All there." + plan() + "\n\n```archive\nThe pages are out.\n```")
    assert t["messages"][-1]["role"] == "agent" and t["suggest_archive"]


def test_a_turn_of_its_own_that_moves_nothing_stalls(home):
    tid = store.create_thread("zero", "Write the pages")["id"]
    turn(tid, "Page 1 is out." + plan())
    t = turn(tid, "Still thinking about page 2." + plan("~"))
    assert t["messages"][-1]["role"] == "agent" and t["needs_you"] and t["why"] == "stalled"
    assert "finished no step" in t["onward"]["stalled"]
    store.add_message("zero", tid, "You", "user", "Carry on with the plan.", pending=True)  # the owner's word: from zero again
    t = turn(tid, "On it." + plan("~"))
    assert t["messages"][-1]["onward"]["n"] == 1


def test_a_step_ticked_with_no_check_does_not_count(home):
    tid = store.create_thread("zero", "Write the pages")["id"]
    turn(tid, "Page 1 is out." + plan())
    t = turn(tid, "Page 2 is out, trust me." + plan("x"))
    assert t["why"] == "stalled" and "no check" in t["onward"]["stalled"]


def test_no_more_than_the_turns_allowed_and_zero_switches_it_off(home):
    settings.set_preferences(onward_turns=1)
    tid = store.create_thread("zero", "Write the pages")["id"]
    turn(tid, "Page 1 is out." + plan())
    t = turn(tid, "Page 2 is out." + plan("x") + OK)
    assert t["why"] == "stalled" and "1 turns in a row" in t["onward"]["stalled"]
    settings.set_preferences(onward_turns=0)
    tid = store.create_thread("zero", "Write the pages")["id"]
    t = turn(tid, "Page 1 is out." + plan())
    assert t["messages"][-1]["role"] == "agent" and not t["needs_you"]


def test_a_failed_check_is_fixed_once_then_the_owner_is_asked(home):
    bad = "\n\n```checks\n- pytest | 2 failed\n```"
    tid = store.create_thread("zero", "Fix the parser")["id"]
    t = turn(tid, "Done, but." + bad)
    last = t["messages"][-1]
    assert last["onward"]["fix"] and "`pytest`: 2 failed" in last["text"] and not t["needs_you"]
    t = turn(tid, "Still red." + bad)
    assert t["messages"][-1]["role"] == "agent" and t["needs_you"] and t["why"] == "error"
    tid = store.create_thread("zero", "Fix the parser")["id"]
    turn(tid, "Done, but." + bad + plan())
    t = turn(tid, "Green now." + OK + plan())  # fixed: back to the plan, with no step asked of that turn
    assert t["messages"][-1]["onward"] == {"n": 2, "of": 10, "fix": False}


def test_the_owner_comes_first_and_the_reserve_holds_these_turns(home):
    tid = store.create_thread("zero", "Write the pages")["id"]
    t = store.get_thread("zero", tid)
    t["messages"][0].pop("pending")
    t["run"] = {"sent": [0]}
    store.save_thread(t)
    store.add_message("zero", tid, "You", "user", "Wait, one thing.", pending=True)  # written while the agent worked
    agent._finish("zero", tid, "Page 1 is out." + plan())
    t = store.get_thread("zero", tid)
    assert t["messages"][-1]["role"] == "agent" and not any(m.get("onward") for m in t["messages"])
    mine, yours = [{"who": "Swim", "onward": {"n": 1}}], [{"who": "You"}]
    low = {"windows": {"five_hour": {"used": 0.9, "resets": 9e12}}}
    import swim.usage as usage
    was, usage.usage = usage.usage, lambda: low
    try:
        assert budget.holds({}, mine) == "five_hour" and not budget.holds({}, yours) and not budget.holds({}, [*mine, *yours])
    finally:
        usage.usage = was


def test_the_padlock_is_for_a_tool_refused_only(home):
    tid = store.create_thread("zero", "Ask")["id"]
    agent._finish("zero", tid, "Which?\n\n```questions\n? Which?\n- A\n- B\n```", needs_you=False, why="")
    assert store.get_thread("zero", tid)["why"] == "reply"


def test_the_next_turn_starts_by_itself(fake_claude):
    """End to end on the fake Claude Code, which replies "Hi." and ticks nothing: one turn by itself, then stalled."""
    from swim import records
    (fake_claude / "signed-in").touch()
    tid = store.create_thread("zero", "Write the pages")["id"]
    records.set_plan("zero", tid, [{"title": "Page 1", "status": "todo", "sub": False}], by="Zero")
    agent.start("zero", tid, 4747)
    end = __import__("time").time() + 20
    while __import__("time").time() < end and store.get_thread("zero", tid).get("why") != "stalled":
        __import__("time").sleep(0.2)
    t = _wait_idle("zero", tid)
    assert [m["role"] for m in t["messages"]] == ["user", "agent", "user", "agent"]
    assert t["messages"][2]["onward"]["n"] == 1 and not t["messages"][2].get("pending")
    assert t["why"] == "stalled" and t["needs_you"]
