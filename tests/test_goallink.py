from datetime import timedelta

from fastapi.testclient import TestClient

from swim import day, goallink, records, store, titles

from test_day import NOW, home, turn_on  # noqa: F401  a home with Kestrel, a Wednesday morning
from test_history import H


def _reply(wid, tid):
    store.add_message(wid, tid, "You", "user", "go")
    store.add_message(wid, tid, "Main", "agent", "done")


def test_a_day_with_no_goals_has_no_list(home):
    store.create_thread("kestrel", "a thread")
    assert goallink.listed("kestrel", NOW) is None
    day.set_goals(["#kestrel finish the contract"], NOW)
    assert goallink.listed("kestrel", NOW) == {}
    day.freestyle(True, NOW)
    assert goallink.listed("kestrel", NOW) is None


def test_a_thread_is_on_the_list_by_its_task_its_own_link_or_its_parent(home):
    day.set_week(["Ship #kestrel"], NOW)
    day.set_goals(["#kestrel finish the contract"], NOW)
    [g] = day.record(NOW.date())["fields"]["goals"]
    tied, side = store.create_thread("kestrel", "the contract"), store.create_thread("kestrel", "a whim")
    records.update("kestrel", "task", g["task"], {"thread": tied["id"]}, "you")
    sub = store.create_thread("kestrel", "a part of it", parent=tied["id"])
    assert goallink.listed("kestrel", NOW) == {tied["id"]: "finish the contract", sub["id"]: "finish the contract"}

    [task, week] = goallink.options("kestrel", NOW)
    assert task == {"task": g["task"], "text": "finish the contract"} and week["text"] == "Ship #kestrel"
    goallink.link("kestrel", side["id"], {"week": week["week"]}, goallink.YOU, NOW)
    assert goallink.listed("kestrel", NOW)[side["id"]] == "Ship #kestrel"
    goallink.link("kestrel", tied["id"], {}, goallink.YOU, NOW)  # the owner: a side quest, whatever its task says
    on = goallink.listed("kestrel", NOW)
    assert tied["id"] not in on and sub["id"] not in on
    goallink.link("kestrel", tied["id"], None, goallink.YOU, NOW)
    assert tied["id"] in goallink.listed("kestrel", NOW)
    try:
        goallink.link("kestrel", side["id"], {"task": "t-nope"}, goallink.YOU, NOW)
        raise AssertionError("a goal that is not on the list")
    except ValueError:
        pass

    # the next day: the task under the week's goal stays on the list, once that day has goals of its own
    later = NOW + timedelta(days=1)
    assert goallink.listed("kestrel", later) is None
    day.set_goals(["#kestrel something else"], later)
    assert tied["id"] in goallink.listed("kestrel", later) and side["id"] in goallink.listed("kestrel", later)


def test_the_step_links_and_the_owners_word_stays(home):
    day.set_goals(["#kestrel finish the contract", "#kestrel call the bank"], NOW)
    t = store.create_thread("kestrel", "contract clauses")
    opts = goallink.offer("kestrel", t, NOW)
    assert goallink.lines(opts) == "1. finish the contract\n2. call the bank"
    assert goallink.took("kestrel", t["id"], opts, 1) == {"task": opts[0]["task"]}
    assert store.get_thread("kestrel", t["id"])["goal_by"] == "Swim"
    assert goallink.listed("kestrel", NOW) == {t["id"]: "finish the contract"}
    assert goallink.took("kestrel", t["id"], opts, 0) is None  # on a later read: none after all
    assert goallink.listed("kestrel", NOW) == {}
    goallink.link("kestrel", t["id"], {}, goallink.YOU, NOW)
    t = store.get_thread("kestrel", t["id"])
    assert goallink.offer("kestrel", t, NOW) == []
    assert goallink.took("kestrel", t["id"], opts, 2) is None and store.get_thread("kestrel", t["id"])["goal"] == {}


def test_the_naming_step_is_asked_for_the_goal(home, monkeypatch):
    monkeypatch.setattr(day, "_now", lambda now=None: now or NOW)
    day.set_goals(["#kestrel finish the contract"], NOW)
    t = store.create_thread("kestrel", "clauses")
    _reply("kestrel", t["id"])
    asked = {}

    def run(signature, ws, model="", **inputs):
        asked.update(inputs, fields=set(signature.output_fields))
        return type("Got", (), {"title": "Contract clauses", "goal": 1})()

    monkeypatch.setattr(titles.steps, "run", run)
    assert titles.name("kestrel", t["id"]) == "Contract clauses"
    assert asked["goals"] == "1. finish the contract" and asked["fields"] == {"title", "goal"}
    assert goallink.listed("kestrel", NOW) == {t["id"]: "finish the contract"}


def test_the_lists_say_goal_or_side_and_only_the_owner_links(home, monkeypatch):
    monkeypatch.setattr(day, "_now", lambda now=None: now or NOW)
    from swim.server import app
    c = TestClient(app)
    a, b = store.create_thread("kestrel", "the contract"), store.create_thread("kestrel", "a whim")
    rows = {r["id"]: r for r in c.get("/api/ws/kestrel/threads").json()}
    assert not rows[a["id"]]["side"] and not rows[a["id"]]["goal"]  # no list today
    day.set_goals(["#kestrel finish the contract"], NOW)
    [g] = day.record(NOW.date())["fields"]["goals"]
    got = c.put(f"/api/ws/kestrel/threads/{a['id']}/goal", json={"task": g["task"]}, headers=H).json()
    assert got["for_goal"]["text"] == "finish the contract" and got["for_goal"]["by"] == "you"
    rows = {r["id"]: r for r in c.get("/api/ws/kestrel/threads").json()}
    assert rows[a["id"]]["goal"] == "finish the contract" and not rows[a["id"]]["side"]
    assert rows[b["id"]]["side"] and not rows[b["id"]]["goal"]
