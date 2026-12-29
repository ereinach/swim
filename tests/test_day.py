import shutil
from datetime import datetime, timedelta

import pytest

from swim import auth, dashboard, day, people, records, store

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    monkeypatch.setattr(day, "_meeting", lambda now: False)
    store.init()
    folder = tmp_path / "kestrel"
    folder.mkdir()
    store.add_workspace(str(folder), "Kestrel")
    return tmp_path


# a Wednesday morning
NOW = datetime(2026, 11, 11, 9, 20).astimezone()


def turn_on(**a):
    store.update_workspace("zero", {"accountability": day.clean({"goals": True, **a})})


def test_settings_are_checked():
    assert day.clean({}) == day.DEFAULTS
    with pytest.raises(ValueError, match="days"):
        day.clean({"days": [7]})
    with pytest.raises(ValueError, match="drift"):
        day.clean({"drift": 0})
    a = day.clean({"goals": 1, "days": [4, 0, 0], "again": "15", "words": "  tutoie-moi  ", "other": 1})
    assert a["days"] == [0, 4] and a["again"] == 15 and a["words"] == "tutoie-moi" and "other" not in a


def test_the_morning_box_shows_until_a_goal_is_written(home):
    assert day.look(NOW)["morning"] is False  # off
    turn_on()
    assert day.look(NOW)["morning"] is True
    assert day.look(NOW.replace(day=14))["morning"] is False  # a Saturday: not one of the days
    day.skip(NOW)
    assert day.look(NOW + timedelta(minutes=5))["morning"] is False
    assert day.look(NOW + timedelta(minutes=10))["morning"] is True  # back after `again` minutes
    day.set_goals(["#kestrel finish the contract"], NOW)
    assert day.look(NOW + timedelta(minutes=30))["morning"] is False


def test_a_line_names_its_workspace_task_and_people(home):
    jane = people.create({"name": "Jane Park"})["id"]
    t = records.create("kestrel", "task", {"title": "Envoyer contrat"})
    g = day.parse("#kestrel +Envoyer contrat @Jane Park today")
    assert g == {"text": "Envoyer contrat @Jane Park today", "workspace": "kestrel", "task": t["id"], "title": "",
                 "people": [jane], "goal": "", "kind": "action", "word": ""}
    g = day.parse("+Envoyer contrat")  # no workspace named: found in all of them
    assert g["workspace"] == "kestrel" and g["task"] == t["id"]
    g = day.parse("#nowhere +Call the bank @Nobody")
    assert g == {"text": "#nowhere Call the bank @Nobody", "workspace": "zero", "task": None, "title": "Call the bank",
                 "people": [], "goal": "", "kind": "action", "word": ""}


def test_goals_tie_tasks_due_today(home):
    t = records.create("kestrel", "task", {"title": "Envoyer contrat", "due": "2026-12-01"})
    v = day.set_goals(["#kestrel +Envoyer contrat", "#kestrel write the release notes", ""], NOW)
    assert [g["workspace"] for g in v["goals"]] == ["kestrel", "kestrel"]
    assert records.get("kestrel", "task", t["id"])["fields"]["due"] == "2026-11-11"
    new = records.get("kestrel", "task", v["goals"][1]["task"])["fields"]
    assert new["title"] == "write the release notes" and new["due"] == "2026-11-11"
    with pytest.raises(ValueError):
        day.set_goals(["", " "], NOW.replace(day=12))


def test_ticking_a_goal_does_its_task_and_shows(home):
    v = day.set_goals(["#kestrel write the release notes"], NOW)
    g = v["goals"][0]
    v = day.tick(g["id"], True, NOW)
    assert v["goals"][0]["done"] and "task done" in v["goals"][0]["seen"]
    assert records.get("kestrel", "task", g["task"])["fields"]["status"] == "done"


def test_the_hour_takes_over_once(home):
    turn_on(hourly=True)
    day.set_goals(["#kestrel write the release notes"], NOW)
    assert day.look(NOW.replace(hour=11, minute=1))["hour"] is None  # not on the hour: at :55
    at = NOW.replace(hour=11, minute=55)
    assert day.look(at)["hour"] == "11"
    day.shown("11", at)
    assert day.look(at + timedelta(minutes=1))["hour"] is None
    assert day.look(at.replace(minute=20))["hour"] is None
    v = day.check_in("halfway", ["g1"], at)
    c = v["checkins"][0]
    assert c["text"] == "halfway" and c["done"] == ["g1"] and v["goals"][0]["done"]


def test_zeros_main_reads_the_day(home):
    assert day.for_agent("zero", NOW) == ""
    day.set_goals(["#kestrel write the release notes"], NOW)
    day.check_in("on it", [], NOW.replace(hour=11))
    said = day.for_agent("zero", NOW.replace(hour=11, minute=5))
    assert "write the release notes" in said and "on it" in said
    assert day.for_agent("kestrel", NOW) == ""


def test_the_guardian_speaks_on_drift_once_an_hour(home, monkeypatch):
    turn_on(voice=True, words="Parle-moi en français, gentiment.")
    day.set_goals(["#kestrel write the release notes"], NOW)
    for i in range(40):  # 40 minutes on Zero do not count; 40 on a workspace no goal is for do
        dashboard.seen("zero", NOW + timedelta(minutes=i))
    other = home / "other"
    other.mkdir()
    store.add_workspace(str(other), "Other")
    for i in range(40):
        dashboard.seen("other", NOW + timedelta(minutes=i))
    at = NOW + timedelta(minutes=45)
    assert "100 %" in day.why(at, day.settings(), records.find("zero", "day")[0]["fields"]["goals"])
    started = []
    monkeypatch.setattr(day.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda s: started.append(args)})())
    assert day.look(at)["say"] == ""  # being written
    assert len(started) == 1
    day._writing.clear()
    day._note(at.date(), said=[{"cause": "drift", "words": "Hé, Kestrel t'attend.", "at": ""}])
    assert day.look(at, calling=True)["say"] == ""  # never during a call
    assert day.look(at)["say"] == "Hé, Kestrel t'attend."
    assert day.look(at + timedelta(minutes=30))["say"] == ""  # once an hour at most
    assert len(started) == 1


def test_a_mail_logged_to_the_person_shows(home):
    jane = people.create({"name": "Jane Park"})["id"]
    v = day.set_goals(["#kestrel send the contract @Jane Park"], NOW)
    assert v["goals"][0]["seen"] == []
    people.log([jane], "Sent the contract", NOW.date().isoformat(), "mail", "kestrel")
    assert "mail sent to Jane Park" in day.progress(v["goals"][0], NOW)


def test_the_evening_review_carries_goals_to_the_next_morning(home):
    turn_on()
    v = day.set_goals(["#kestrel write the release notes", "#kestrel call the printer"], NOW)
    day.tick("g1", True, NOW)
    friday = NOW.replace(day=13)  # the review on a Friday carries to Monday
    day.set_goals(["#kestrel +call the printer"], friday)
    evening = friday.replace(hour=18, minute=5)
    assert day.look(friday.replace(hour=17))["evening"] is False
    assert day.look(evening)["evening"] is True
    day.skip(evening, "evening")
    assert day.look(evening + timedelta(minutes=5))["evening"] is False
    task = v["goals"][1]["task"]
    v = day.review("slow day", ["g1"], evening + timedelta(minutes=10))
    assert v["review"]["carry"] == ["g1"] and day.look(evening + timedelta(minutes=20))["evening"] is False
    assert records.get("kestrel", "task", task)["fields"]["due"] == "2026-11-16"  # Monday
    assert day.waiting(NOW.replace(day=14)) == []  # Saturday: not yet
    monday = NOW.replace(day=16)
    assert [w["line"] for w in day.waiting(monday)] == ["#kestrel +call the printer"]
    assert day.view(monday)["carried"][0]["task"] == task
    day.let_go("kestrel", task, monday)  # deleted from the morning box: no longer carried
    assert day.waiting(monday) == [] and day.view(monday)["carried"] == []
    records.update("kestrel", "task", task, {"due": "2026-11-16"})  # put back on the day
    v = day.set_goals([w["line"] for w in day.waiting(monday)], monday)
    assert v["goals"][0]["task"] == task and v["goals"][0]["carried"] == "2026-11-13"
    assert "Evening review" in day.for_agent("zero", evening + timedelta(minutes=30))


def test_a_goal_let_go_loses_its_due_day(home):
    v = day.set_goals(["#kestrel call the printer"], NOW)
    day.review("", [], NOW.replace(hour=19))
    assert records.get("kestrel", "task", v["goals"][0]["task"])["fields"]["due"] is None
    assert day.waiting(NOW.replace(day=12)) == []


def test_unreviewed_open_goals_show_next_day_to_keep_or_delete(home):
    v = day.set_goals(["#kestrel one", "#kestrel two"], NOW)
    day.tick("g1", True, NOW)
    t1, t2 = v["goals"][0]["task"], v["goals"][1]["task"]
    tomorrow = NOW + timedelta(days=1)
    assert [u["task"] for u in day.view(tomorrow)["unfinished"]] == [t2]
    day.let_go("kestrel", t2, tomorrow)
    assert day.view(tomorrow)["unfinished"] == []
    assert records.get("kestrel", "task", t2)["fields"]["due"] is None
    assert records.get("kestrel", "task", t1)["fields"]["status"] == "done"


def test_tasks_of_one_title_show_once_and_merge_into_one(home):
    a = records.create("kestrel", "task", {"title": "Call the printer", "owner": "you", "due": "2026-11-10", "note": "ask for the proofs"})
    b = records.create("kestrel", "task", {"title": "call  the printer", "owner": "you", "due": "2026-11-10", "note": "and the invoice"})
    tomorrow = NOW + timedelta(days=1)
    rows = day.view(tomorrow)["unfinished"]
    assert len(rows) == 1 and sorted([rows[0]["task"], *rows[0]["twins"]]) == sorted([a["id"], b["id"]])
    keep, twin = rows[0]["task"], rows[0]["twins"][0]
    v = day.merge("kestrel", keep, [twin], tomorrow)
    assert v["unfinished"][0]["twins"] == []
    gone = records.get("kestrel", "task", twin)["fields"]
    assert gone["status"] == "done" and f"Merged into {keep}" in gone["note"]
    kept = records.get("kestrel", "task", keep)["fields"]["note"]
    assert "ask for the proofs" in kept and "and the invoice" in kept


def test_a_sheet_left_open_past_midnight_answers_for_its_own_day(home):
    v = day.set_goals(["#kestrel one", "#kestrel two"], NOW)
    day.tick("g1", True, NOW.replace(hour=23, minute=50), on=NOW.date().isoformat())
    later = NOW + timedelta(days=1)
    r = day.review("late", ["g2"], later, on=NOW.date().isoformat())
    assert r["review"] is None  # today (the next day) has no review: it went to the day it was opened for
    assert day.view(later, on=NOW.date().isoformat())["review"]["carry"] == ["g2"]
    assert records.get("kestrel", "task", v["goals"][1]["task"])["fields"]["due"] >= later.date().isoformat()


def test_a_postponed_task_waits_at_the_bottom_and_counts(home):
    day.set_goals(["#kestrel one"], NOW)
    later = NOW + timedelta(days=3)
    [u] = day.view(later)["unfinished"]
    assert u["from"] == NOW.date().isoformat() and u["times"] == 0
    v = day.postpone(u["workspace"], u["task"], later)
    assert v["unfinished"] == []
    [p] = v["postponed"]
    assert p["task"] == u["task"] and p["times"] == 1 and p["line"] == "#kestrel +one"
    assert records.get("kestrel", "task", u["task"])["fields"]["due"] is None
    v = day.set_goals([p["line"]], later)  # put back on today: it leaves the bottom, its count stays
    assert v["postponed"] == [] and v["goals"][0]["task"] == u["task"] and v["goals"][0]["times"] == 1
    v = day.review("", [], later.replace(hour=19), postpone=["g1"])  # postponed again, at the evening review
    assert v["review"]["postpone"] == ["g1"] and v["review"]["drop"] == []
    assert [x["times"] for x in v["postponed"]] == [2]
    v = day.review("again", [], later.replace(hour=20), postpone=["g1"])  # reviewed again: not counted twice
    assert [x["times"] for x in v["postponed"]] == [2]
    v = day.let_go("kestrel", u["task"], later)  # deleted: out of the day, its count starts again
    assert v["postponed"] == []
    assert records.get("kestrel", "task", u["task"])["fields"]["postponed"] == 0


def test_todos_group_under_the_goals_of_the_week(home):
    v = day.set_week(["Ship the kestrel", "*Sell it", "ship the kestrel"], NOW)
    ship, sell = v["week"]["goals"]
    assert (ship["text"], sell["text"]) == ("Ship the kestrel", "Sell it") and ship["id"] == "2026-W46-1"
    g = day.parse("#kestrel write the notes *Ship the kestrel", NOW)
    assert g["goal"] == ship["id"] and g["text"] == "write the notes"
    assert day.parse("*Nothing like it call", NOW)["goal"] == ""
    v = day.set_goals(["#kestrel write the notes *Ship the kestrel", "#kestrel *Sell it call the printer", "tidy"], NOW)
    assert [x["goal"] for x in v["goals"]] == [ship["id"], sell["id"], ""]
    assert "for the week's goal: Sell it" in day.for_agent("zero", NOW) and "This week's goals" in day.for_agent("zero", NOW)
    # a todo left open comes back under its goal: carried to the morning box, or from the unfinished
    tomorrow = NOW + timedelta(days=1)
    assert day.waiting(tomorrow)[0]["line"] == "#kestrel +write the notes *Ship the kestrel"
    assert "#kestrel +call the printer *Sell it" in [u["line"] for u in day.view(tomorrow)["unfinished"]]
    v = day.set_goals(["#kestrel +call the printer"], tomorrow)  # the goal not named again: still under it
    assert v["goals"][0]["goal"] == sell["id"]
    v = day.week_tick(sell["id"], True, tomorrow)
    assert v["week"]["goals"][1]["done"]
    v = day.week_drop(ship["id"], tomorrow)
    assert [k["text"] for k in v["week"]["goals"]] == ["Sell it"]
    v = day.set_week(["Another"], tomorrow)
    assert v["week"]["goals"][1]["id"] == "2026-W46-3"  # a number is never used twice
    # the next week starts with none: what was left open is offered
    monday = NOW.replace(day=16)
    assert day.week_view(monday) == {"week": "2026-W47", "goals": [], "left": ["Another"]}
    assert day.parse("x *Another", monday)["goal"] == ""


def test_zero_knows_what_could_come_next_without_goals(home):
    """"What is my next task today?" in the quick bar: Zero's Main reads what is due, late, and ready or almost."""
    rec = lambda **f: records.create("kestrel", "task", {"owner": "you", **f})
    rec(title="Pay the invoice", due="2026-11-11")
    rec(title="Old draft", due="2026-11-09")
    spec = rec(title="Write the spec", status="run")
    rec(title="Build it", blocked_by=[spec["id"]])  # almost ready: what it waits on is under way
    later = rec(title="Ship it")
    rec(title="Test it", blocked_by=[later["id"]])  # waits on a task not started: not proposed
    rec(title="Agent's own", owner="agent")
    n = day.next_up(NOW)
    assert [u["title"] for u in n["due"]] == ["Pay the invoice"]
    assert [u["title"] for u in n["late"]] == ["Old draft"]
    assert [u["title"] for u in n["ready"]] == ["Write the spec", "Ship it", "Build it"]
    said = day.for_agent("zero", NOW)
    assert "No goals set for today" in said and "Pay the invoice" in said and "past their due day" in said
    assert "Build it" in said and "waits on Write the spec (run)" in said and "Test it" not in said and "Agent's own" not in said


def test_a_wrapped_day_takes_the_screen_no_more(home):
    turn_on(hourly=True)
    day.set_goals(["#kestrel one", "#kestrel two", "#kestrel three", "#kestrel four"], NOW)
    day.tick("g1", True, NOW)
    evening = NOW.replace(hour=18, minute=10)
    assert day.look(evening)["evening"] is True
    day.skip(evening, "working")  # Keep working: the review does not come back by itself, the hours do
    assert day.look(evening + timedelta(minutes=30))["evening"] is False
    assert day.look(evening.replace(minute=55))["hour"] == "18"
    v = day.review("done", [], evening.replace(hour=19), postpone=["g3"], drop=["g4"])  # Wrap my day
    assert v["review"]["carry"] == ["g2"] and v["review"]["postpone"] == ["g3"] and v["review"]["drop"] == ["g4"]
    assert day.look(evening.replace(hour=19, minute=55))["hour"] is None
    assert day.look(evening.replace(hour=19, minute=55))["evening"] is False


def test_todos_go_under_the_weeks_goal_that_names_their_workspace(home):
    other = home / "jane"
    other.mkdir()
    store.add_workspace(str(other), "Jane Park")
    wid = next(w["id"] for w in store.workspaces() if w["name"] == "Jane Park")
    v = day.set_week(["Avancer #kestrel", "Une offre #jane park", "Sans espace"], NOW)
    ship, offer, _ = v["week"]["goals"]
    assert [k["workspace"] for k in v["week"]["goals"]] == ["kestrel", wid, ""]  # the hover cards filter by it
    v = day.set_goals(["#kestrel write the notes", f"#{wid} le contenu", "tidy"], NOW)
    assert [g["goal"] for g in v["goals"]] == [ship["id"], offer["id"], ""]
    # a day written before: its todos under no goal are shown under the one naming their workspace
    r = records.find("zero", "day")[0]
    records.update("zero", "day", r["id"], {"goals": [{**g, "goal": ""} for g in r["fields"]["goals"]]}, "you")
    assert [g["goal"] for g in day.view(NOW)["goals"]] == [ship["id"], offer["id"], ""]


def test_a_goal_of_the_week_may_hold_marks(home):
    """A goal clicked in the morning box is put in whole, `#` and all: the `*` still names it."""
    v = day.set_week(["Finish the 2027 offer #kestrel talks"], NOW)
    goal = v["week"]["goals"][0]
    g = day.parse("#kestrel +draft the deck *Finish the 2027 offer #kestrel talks", NOW)
    assert (g["goal"], g["workspace"], g["title"]) == (goal["id"], "kestrel", "draft the deck")
    g = day.parse(" *finish the 2027 offer #kestrel talks", NOW)  # the caret waited before the mark, nothing written
    assert g["goal"] == goal["id"]
    assert day.parse("*Finish the 2027 offer call", NOW)["goal"] == ""


# ------------------------------------------------------------------- freestyle, waiting items, stats, threads

def test_a_waiting_line_is_known_by_its_keyword(home):
    gabriel = people.create({"name": "Gabriel"})["id"]
    for line in ("attente @Gabriel signer les minutes", "Attente: @Gabriel signer les minutes",
                 "ATTENTE : @Gabriel signer les minutes", "#kestrel àttente @Gabriel signer les minutes"):
        g = day.parse(line)
        assert g["kind"] == "waiting" and g["word"] == "attente" and g["people"] == [gabriel], line
        assert g["text"] == "@Gabriel signer les minutes", line
    g = day.parse("Waiting: the bank's answer")
    assert g["kind"] == "waiting" and g["word"] == "waiting" and g["text"] == "the bank's answer"
    for line in ("waitinglist cleanup", "call about the attente", "sign the minutes"):
        assert day.parse(line)["kind"] == "action", line


def test_a_waiting_item_leaves_the_count_and_is_carried_by_itself(home):
    turn_on(hourly=True)
    v = day.set_goals(["#kestrel write the notes", "#kestrel attente @Gabriel signer les minutes"], NOW)
    assert [g["text"] for g in v["goals"]] == ["write the notes"]
    w = v["waiting"][0]
    assert w["kind"] == "waiting" and w["since"] == "2026-11-11" and w["days"] == 0 and w["who"] == "Gabriel"
    assert records.get("kestrel", "task", w["task"])["fields"]["status"] == "block"
    day.tick(v["goals"][0]["id"], True, NOW)
    assert day.stats(NOW)["days"][-1]["state"] == "complete"  # the waiting item does not count
    day.review("", [], NOW + timedelta(hours=9))
    nxt = NOW + timedelta(days=1)
    v = day.view(nxt)
    assert v["waiting"][0]["days"] == 1 and v["waiting"][0]["on"] == "2026-11-11"
    assert all("minutes" not in c["line"] for c in v["carried"]) and not v["unfinished"]
    v = day.set_goals(["#kestrel another thing"], nxt)
    assert [g["text"] for g in v["waiting"]] == ["@Gabriel signer les minutes"] and v["waiting"][0]["on"] == "2026-11-12"
    day.tick(v["waiting"][0]["id"], True, nxt)  # done: it is closed
    assert records.get("kestrel", "task", w["task"])["fields"]["status"] == "done"
    assert not day.view(nxt + timedelta(days=1))["waiting"]


def test_a_waiting_item_is_nudged_after_three_days(home):
    turn_on(days=list(range(7)))
    gabriel = people.create({"name": "Gabriel"})["id"]
    day.set_goals(["attente @Gabriel signer les minutes du projet", "write"], NOW)
    for n in (1, 2):
        assert not any(c.get("nudge") for c in day.view(NOW + timedelta(days=n))["carried"])
        day.set_goals(["write more"], NOW + timedelta(days=n))
    lines = [c["line"] for c in day.view(NOW + timedelta(days=3))["carried"] if c.get("nudge")]
    assert lines == ["Relancer @Gabriel : signer les minutes du projet"]
    v = day.set_goals(lines, NOW + timedelta(days=3))
    assert v["goals"][0]["text"] == "Relancer @Gabriel : signer les minutes du projet"
    assert v["goals"][0]["people"] == [gabriel]
    for n in (4, 5):  # offered once, then again three days later
        assert not any(c.get("nudge") for c in day.view(NOW + timedelta(days=n))["carried"])
        day.set_goals(["x"], NOW + timedelta(days=n))
    assert any(c.get("nudge") for c in day.view(NOW + timedelta(days=6))["carried"])
    day.set_goals(["waiting: @Gabriel the invoice"], NOW + timedelta(days=6))
    w = day.view(NOW + timedelta(days=9))["carried"]
    assert "Nudge @Gabriel about the invoice" in [c["line"] for c in w]


def test_a_goal_switches_between_action_and_waiting(home):
    v = day.set_goals(["#kestrel sign the minutes"], NOW)
    gid, task = v["goals"][0]["id"], v["goals"][0]["task"]
    v = day.set_kind(gid, "waiting", NOW)
    assert not v["goals"] and v["waiting"][0]["since"] == "2026-11-11"
    assert records.get("kestrel", "task", task)["fields"]["status"] == "block"
    v = day.set_kind(gid, "action", NOW)
    assert v["goals"][0]["id"] == gid and not v["waiting"]
    assert records.get("kestrel", "task", task)["fields"]["status"] == "todo"


def test_freestyle_keeps_the_screen_quiet(home):
    turn_on(hourly=True, voice=True, evening="18:00")
    assert day.look(NOW)["morning"] is True
    v = day.freestyle(True, NOW)
    assert v["freestyle"] is True
    quiet = {"morning": False, "hour": None, "evening": False, "say": ""}
    assert {k: day.look(NOW)[k] for k in quiet} == quiet
    day.set_goals(["#kestrel write"], NOW)
    for at in (NOW.replace(minute=56), NOW.replace(hour=19)):
        assert {k: day.look(at)[k] for k in quiet} == quiet
    assert day.settings()["days"] == [0, 1, 2, 3, 4]  # the settings' days stay
    day.freestyle(False, NOW)
    assert day.look(NOW.replace(hour=10, minute=56))["hour"] == "10"


def test_the_stats_count_the_days(home):
    turn_on()  # Monday to Friday
    mon = datetime(2026, 11, 2, 9).astimezone()
    day.set_goals(["a", "b"], mon)  # Mon: complete
    for g in day.view(mon)["goals"]:
        day.tick(g["id"], True, mon)
    v = day.set_goals(["a", "b", "waiting: @x c"], mon + timedelta(days=1))  # Tue: partial, waiting aside
    day.tick(v["goals"][0]["id"], True, mon + timedelta(days=1))
    day.freestyle(True, mon + timedelta(days=2))  # Wed: free
    # Thu: no goals, a working day: missed; Sat, Sun: off
    s = day.stats(mon + timedelta(days=7))  # the next Monday, nothing yet
    by = {x["date"]: x for x in s["days"]}
    assert by["2026-11-02"]["state"] == "complete" and by["2026-11-03"]["state"] == "partial"
    assert by["2026-11-03"]["score"] == 0.5 and by["2026-11-03"]["set"] == 2
    assert by["2026-11-04"]["state"] == "free" and by["2026-11-05"]["state"] == "missed"
    assert by["2026-11-07"]["state"] == "off" and by["2026-11-01"]["state"] == "none"  # before the first day kept
    m = s["month"]
    assert {k: m[k] for k in ("set", "complete", "rate", "score", "free", "missed")} == \
        {"set": 2, "complete": 1, "rate": 50, "score": 75, "free": 1, "missed": 2}  # Thu, Fri; today is not over
    assert m["goals"] == 4 and m["done_per_day"] == 1.5 and m["threads_per_goal"] == 0.0
    assert s["week"]["set"] == 0  # today not over yet


def test_threads_working_on_a_goal_show_with_their_turns(home):
    t = store.create_thread("kestrel", "Draft the contract")
    v = day.set_goals(["#kestrel draft the contract"], NOW)
    records.update("kestrel", "task", v["goals"][0]["task"], {"thread": t["id"]}, "you")
    th = store.get_thread("kestrel", t["id"])
    stamp = NOW.isoformat(timespec="seconds")
    th["messages"] += [{"id": 2, "who": "agent", "role": "agent", "text": "done", "time": stamp},
                       {"id": 3, "who": "agent", "role": "agent", "text": "old", "time": "2026-11-10T09:00:00+00:00"}]
    store.save_thread(th)
    g = day.view(NOW)["goals"][0]
    assert [(x["id"], x["turns"]) for x in g["threads"]] == [(t["id"], 1)]


def test_the_stats_say_what_served_each_goal_of_the_week(home):
    mon = datetime(2026, 11, 2, 9).astimezone()
    day.set_week(["Ship the offer #kestrel", "Taxes"], mon)
    v = day.set_goals(["write the page *Ship the offer #kestrel", "call the client *Ship the offer #kestrel", "tidy"], mon)
    day.tick(v["goals"][0]["id"], True, mon)
    w = day.stats(mon + timedelta(days=1))["weeks"][0]
    assert w["week"] == "2026-W45"
    assert [(g["text"], g["set"], g["finished"]) for g in w["goals"]] == [("Ship the offer #kestrel", 2, 1), ("Taxes", 0, 0)]
    assert w["other"] == {"set": 1, "finished": 0}


def test_a_new_day_after_a_missed_one_offers_what_was_open_without_filling_it_in(home):
    turn_on()
    v = day.set_goals(["#kestrel write the notes", "#kestrel call"], NOW)
    day.tick(v["goals"][1]["id"], True, NOW)
    nxt = NOW + timedelta(days=1)
    v = day.view(nxt)
    assert v["fresh"] is False  # yesterday had goals
    offered = lambda v: [c["line"] for c in v["carried"] + v["unfinished"]]  # one list to pick from, nothing prefilled
    assert offered(v) == ["#kestrel +write the notes"]
    v = day.set_goals(["#kestrel something else"], nxt)
    assert offered(v) == ["#kestrel +write the notes"]  # still offered once the day started
    v = day.set_goals(["#kestrel +write the notes"], nxt)
    assert not offered(v)  # picked
    assert day.view(nxt + timedelta(days=2))["fresh"] is True  # Friday had no goals


def test_progress_counts_subtasks(home):
    v = day.set_goals(["#kestrel ship"], NOW)
    task = v["goals"][0]["task"]
    records.create("kestrel", "task", {"title": "a", "parent": task, "status": "done"})
    records.create("kestrel", "task", {"title": "b", "parent": task})
    assert "1/2 subtasks done" in day.view(NOW)["goals"][0]["seen"]
