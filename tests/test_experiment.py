"""!!experiment and !!race: a loop judged by a number, and several agents on one brief (experiment.py, race.py)."""
import time

import pytest
from fastapi.testclient import TestClient

from swim import agent, experiment, race, store
from test_onward import turn
from test_swim import git, home, repo  # noqa: F401  (fixtures)


@pytest.fixture
def started(monkeypatch):
    """No agent really runs: each start is recorded."""
    calls = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port, *a, **k: calls.append(tid) or store.get_thread(wid, tid))
    monkeypatch.setattr(agent, "start_soon", lambda wid, tid, port: calls.append(tid))
    return calls


def settle(wid, tid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        e = store.get_thread(wid, tid).get("experiment") or {}
        if not e.get("measuring"):
            return store.get_thread(wid, tid)
        time.sleep(0.05)
    raise AssertionError("still measuring")


def score(wid, tid, n):
    """What a turn of the agent does: change the file the measure reads."""
    (store.thread_dir(wid, store.get_thread(wid, tid)) / "score.txt").write_text(f"took {n} ms\n")


def test_the_owner_s_words_and_the_agent_s_block():
    assert experiment.given("40 Make it faster cmd: cat out.txt | tail -1 | lower") == (
        "Make it faster", 40, {"cmd": "cat out.txt | tail -1", "better": "lower", "timeout": 30, "expect": "", "pattern": ""})
    assert experiment.given("Make it faster") == ("Make it faster", None, None)
    body, p = experiment.parse("Here is how.\n\n```experiment\ncmd: uv run bench.py\nbetter: higher\ntimeout: 5\nexpect: 72\n```\n")
    assert body == "Here is how." and p == {"cmd": "uv run bench.py", "better": "higher", "timeout": 5, "expect": "72", "pattern": ""}
    assert experiment.parse("```experiment\nbetter: lower\n```")[1] is None  # no command: no proposal
    assert experiment.score("step 3\nval_bpb: 0.9979\ntook 300 s") == 300
    assert experiment.score("step 3\nval_bpb: 0.9979\ntook 300 s", r"^val_bpb:\s*(\S+)") == 0.9979


def test_kept_when_better_reset_when_not(repo, started):
    _, wid = repo
    t = store.create_thread(wid, "Make it faster")
    score(wid, t["id"], 10)
    store.commit_work(wid, t, "baseline file")
    with store.lock:
        t = store.get_thread(wid, t["id"])
        t["messages"][0]["commands"] = ["experiment"]  # the owner's !!experiment
        experiment.begin(t, "Make it faster", 3, {"cmd": "cat score.txt", "better": "lower", "timeout": 1, "expect": "", "pattern": ""})
        store.save_thread(t)
    tid = t["id"]
    t = experiment.start(wid, tid, 0, wait=True)
    e = t["experiment"]
    assert e["state"] == "running" and e["base"] == e["best"] == 10 and started == [tid]
    assert t["messages"][-1]["pending"] and "baseline" in t["messages"][-1]["text"]

    score(wid, tid, 8)
    turn(tid, "Cached the parse.", wid)
    t = settle(wid, tid)
    e = t["experiment"]
    assert e["tries"][0]["kept"] and e["best"] == 8 and e["best_sha"] == store.head(wid, t)
    assert t["messages"][-1]["onward"]["experiment"]["kept"] and len(started) == 2

    score(wid, tid, 9)
    turn(tid, "Tried a bigger buffer.", wid)
    t = settle(wid, tid)
    e = t["experiment"]
    assert not e["tries"][1]["kept"] and e["best"] == 8 and e["since"] == 1
    assert (store.thread_dir(wid, t) / "score.txt").read_text() == "took 8 ms\n"  # back at the best commit
    assert store.head(wid, t) == e["best_sha"] and "back at the best commit" in t["messages"][-1]["text"]

    (store.thread_dir(wid, t) / "score.txt").write_text("nothing\n")  # prints no number: a crash, reverted
    turn(tid, "Broke it.", wid)
    t = settle(wid, tid)
    e = t["experiment"]
    assert e["tries"][2]["crash"] and e["state"] == "done" and "3 tries" in e["why"]  # its budget is spent
    assert t["needs_you"] and t["messages"][-1]["role"] == "agent"
    assert (store.thread_dir(wid, t) / "score.txt").read_text() == "took 8 ms\n"


def test_the_owner_s_message_or_a_card_pauses_it(repo, started):
    _, wid = repo
    t = store.create_thread(wid, "Make it faster")
    score(wid, t["id"], 10)
    with store.lock:
        t = store.get_thread(wid, t["id"])
        t["messages"][0]["commands"] = ["experiment"]  # the owner's !!experiment
        experiment.begin(t, "faster", 10, {"cmd": "cat score.txt", "better": "lower", "timeout": 1, "expect": "", "pattern": ""})
        store.save_thread(t)
    tid = t["id"]
    experiment.start(wid, tid, 0, wait=True)
    t = turn(tid, "Which cache?\n\n```questions\n? Which cache?\n- LRU\n- None\n```", wid)
    assert t["experiment"]["state"] == "paused" and "asks you" in t["experiment"]["why"] and t["needs_you"]
    t = experiment.resume(wid, tid, 0)
    assert t["experiment"]["state"] == "running" and t["messages"][-1]["onward"]["experiment"]["resumed"]
    store.add_message(wid, tid, "You", "user", "Also look at the parser.", pending=True)
    t = turn(tid, "Looked.", wid)
    assert t["experiment"]["state"] == "paused" and "You wrote" in t["experiment"]["why"]


def test_ends_after_tries_with_no_gain(repo, started, monkeypatch):
    _, wid = repo
    monkeypatch.setattr(experiment, "PATIENCE", 2)
    t = store.create_thread(wid, "Make it faster")
    score(wid, t["id"], 10)
    with store.lock:
        t = store.get_thread(wid, t["id"])
        t["messages"][0]["commands"] = ["experiment"]  # the owner's !!experiment
        experiment.begin(t, "faster", 10, {"cmd": "cat score.txt", "better": "lower", "timeout": 1, "expect": "", "pattern": ""})
        store.save_thread(t)
    tid = t["id"]
    experiment.start(wid, tid, 0, wait=True)
    for n in (11, 12):
        score(wid, tid, n)
        turn(tid, f"Tried {n}.", wid)
        t = settle(wid, tid)
    assert t["experiment"]["state"] == "done" and "2 tries in a row" in t["experiment"]["why"]


def test_a_measure_with_no_number_goes_back_to_the_owner(repo, started):
    _, wid = repo
    t = store.create_thread(wid, "Make it faster")
    with store.lock:
        t = store.get_thread(wid, t["id"])
        t["messages"][0]["commands"] = ["experiment"]  # the owner's !!experiment
        experiment.begin(t, "faster", 10, {"cmd": "echo nothing", "better": "lower", "timeout": 1, "expect": "", "pattern": ""})
        store.save_thread(t)
    t = experiment.start(wid, t["id"], 0, wait=True)
    assert t["experiment"]["state"] == "proposing" and "no number" in t["experiment"]["why"] and t["needs_you"] and not started


def test_the_proposal_is_a_card_that_waits(repo, started):
    _, wid = repo
    t = store.create_thread(wid, "Make it faster")
    with store.lock:
        t = store.get_thread(wid, t["id"])
        t["messages"][0]["commands"] = ["experiment"]  # the owner's !!experiment
        experiment.begin(t, "faster", None, None)
        store.save_thread(t)
    t = turn(t["id"], "Here is the measure.\n\n```experiment\ncmd: cat score.txt\nbetter: lower\n```", wid)
    assert t["messages"][-1]["experiment"]["cmd"] == "cat score.txt" and t["needs_you"] and t["why"] == "waiting"
    assert "```" not in t["messages"][-1]["text"] and not t["messages"][-1].get("onward")
    assert "propose it in an experiment block" in experiment.prompt({"experiment": {"state": "proposing"}})


# ------------------------------------------------------------------ races

def test_entrants():
    assert race.entrants("opus sonnet codex Fix the ranking") == ("Fix the ranking", [
        {"label": "opus", "model": "claude-opus-5-5", "runner": "claude"},
        {"label": "sonnet", "model": "claude-sonnet-5-5", "runner": "claude"},
        {"label": "codex", "model": "", "runner": "codex"}])
    assert [e["label"] for e in race.entrants("3 Fix it", "m")[1]] == ["1", "2", "3"]
    assert [e["label"] for e in race.entrants("opus opus Fix it")[1]] == ["opus 1", "opus 2"]
    assert race.entrants("Fix the opus")[1] == []
    with pytest.raises(ValueError):
        race.check(race.entrants("opus Fix it")[1])


def test_a_race_waits_for_the_go_ahead_then_runs_and_is_picked(repo, started):
    root, wid = repo
    from swim import server
    with TestClient(server.app, headers={"X-Swim": "1"}) as client:
        r = client.post(f"/api/ws/{wid}/threads", json={"text": "!!race opus codex Write the parser"})
        assert r.status_code == 200, r.text
        t = r.json()
        tid = t["id"]
        assert t["race"]["state"] == "asked" and t["race"]["brief"] == "Write the parser" and t["needs_you"]
        assert t["race"]["estimate"]["n"] == 2 and not started and not t["messages"][-1].get("pending")
        assert client.post(f"/api/ws/{wid}/threads", json={"text": "!!race opus Write it"}).status_code == 400
        t = client.post(f"/api/ws/{wid}/threads/{tid}/race/go").json()
    subs = [store.get_thread(wid, e["thread"]) for e in store.get_thread(wid, tid)["race"]["entrants"]]
    assert len(started) == 2 and all(s["background"] and s["parent"] == tid and s["racer"]["race"] == tid for s in subs)
    assert subs[0]["model"] == "claude-opus-5-5" and subs[1]["runs_on"] == "codex" and "never merge" in race.prompt(subs[0]).lower()
    work = []
    for s, text in zip(subs, ("a\n", "b\nb\n")):
        (store.thread_dir(wid, s) / "parser.txt").write_text(text)
        work.append(turn(s["id"], "Done.", wid))
    t = store.get_thread(wid, tid)
    assert t["race"]["state"] == "ended" and t["needs_you"]
    rows = race.standing(wid, tid)["rows"]
    assert [r["commits"] for r in rows] == [1, 1] and all(r["state"] == "done" for r in rows)
    t = race.pick(wid, tid, subs[1]["id"])
    assert t["race"]["state"] == "picked" and not t["needs_you"]
    assert (store.thread_dir(wid, t) / "parser.txt").read_text() == "b\nb\n"
    assert all(store.get_thread(wid, s["id"])["archived"] for s in subs)


def test_an_agent_cannot_merge_a_racer(repo, started):
    _, wid = repo
    from swim import permissions, server
    t = store.create_thread(wid, "Write it")
    sub = store.create_thread(wid, "Write it", t["id"])
    store.update_thread(wid, sub["id"], racer={"race": t["id"], "label": "opus", "of": 2})
    with TestClient(server.app) as client:
        r = client.post(f"/api/ws/{wid}/threads/{sub['id']}/merge", headers={"X-Swim-Agent": permissions.badge(wid, sub["id"]), "X-Swim": "1"})
        assert r.status_code == 403
        r = client.post(f"/api/ws/{wid}/threads/{t['id']}/race/pick", json={"thread": sub["id"]},
                        headers={"X-Swim-Agent": permissions.badge(wid, t["id"]), "X-Swim": "1"})
        assert r.status_code == 403
