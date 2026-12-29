"""The line: automated turns run one after the other, the owner's never wait (waitline.py)."""
import os
import signal
import subprocess
import sys
import time

from fastapi.testclient import TestClient

from swim import agent, settings, store, waitline
from test_swim import H, _wait_idle, fake_claude, home  # noqa: F401  (fixtures)


def auto(text="Calendar: **Check**"):
    return store.create_thread("zero", text, who="Calendar")["id"]


def busy(tmp, silent=0):
    """A thread whose automated turn runs, its log last written `silent` seconds ago."""
    tid, log = auto(), tmp / "run.jsonl"
    log.write_text("")
    os.utime(log, (time.time() - silent,) * 2)
    t = store.get_thread("zero", tid)
    t["messages"][0].pop("pending")
    store.save_thread(t)
    store.update_thread("zero", tid, run={"pid": 0, "log": str(log), "auto": True})
    return tid


def test_what_is_automated():
    m = lambda who, text="": {"who": who, "text": text}
    assert waitline.automated([m("Calendar"), m("Habit: Publish"), m("H2H"), m("Swim", "Noctambulist: the night")])
    assert not waitline.automated([m("Calendar"), m("You")])
    assert not waitline.automated([m("Swim", "(From Swim: carry on)")]) and not waitline.automated([])


def test_one_after_the_other_in_order(home, fake_claude, tmp_path):  # noqa: F811
    (fake_claude / "signed-in").touch()
    first = busy(tmp_path)
    a, b = auto(), auto()
    store.update_thread("zero", b, queued="2026-01-01T00:00:00")  # b waited longer
    held = agent.start("zero", a, 4747)
    assert held["queued"] and not agent.running(held) and held["messages"][0]["pending"]
    assert waitline.wake(4747) == []  # no place
    store.update_thread("zero", first, run=None)
    assert not agent.running(agent.start("zero", a, 4747))  # a does not pass before b
    assert waitline.wake(4747)[0] == ("zero", b)
    _wait_idle("zero", b)
    waitline.wake(4747)
    done = _wait_idle("zero", a)
    assert done["messages"][-1]["role"] == "agent" and not done.get("queued") and waitline.waiting() == []


def test_the_owner_never_waits(home, fake_claude, tmp_path):  # noqa: F811
    from swim.server import app
    (fake_claude / "signed-in").touch()
    busy(tmp_path)
    mine = store.create_thread("zero", "hello")["id"]
    assert agent.running(agent.start("zero", mine, 4747))
    _wait_idle("zero", mine)
    a = auto()
    assert agent.start("zero", a, 4747)["queued"]
    store.add_message("zero", a, "You", "user", "now please", pending=True)  # their message takes the thread along
    assert not agent.start("zero", a, 4747).get("queued")
    _wait_idle("zero", a)
    b = auto()
    agent.start("zero", b, 4747)
    with TestClient(app) as client:
        assert client.post(f"/api/ws/zero/threads/{b}/start", headers=H).status_code == 200  # Start now
        assert _wait_idle("zero", b)["messages"][-1]["role"] == "agent"


def test_a_silent_turn_gives_its_place(home, tmp_path):  # noqa: F811
    tid = busy(tmp_path)
    assert waitline.full()
    os.utime(tmp_path / "run.jsonl", (time.time() - waitline.SILENT - 5,) * 2)
    assert not waitline.full() and agent.running(store.get_thread("zero", tid))


def test_the_limit_is_a_preference(home, tmp_path):  # noqa: F811
    busy(tmp_path)
    settings.set_preferences(auto_at_once=2)
    assert not waitline.full()
    settings.set_preferences(auto_at_once=0)
    assert not waitline.full() and waitline.at_once() == 0


def test_one_that_cannot_start_leaves_the_line(home, monkeypatch):  # noqa: F811
    a = auto()
    store.update_thread("zero", a, queued=store.now())
    monkeypatch.setattr(agent, "start", lambda *x, **k: 1 / 0)
    assert waitline.wake(4747) == [] and waitline.waiting() == []


def test_a_stop_that_is_ignored_kills(monkeypatch):
    monkeypatch.setattr(agent, "STOP_WAIT", 0.5)
    p = subprocess.Popen([sys.executable, "-c", "import signal,time;signal.signal(15,signal.SIG_IGN);print(1,flush=True);time.sleep(60)"],
                         stdout=subprocess.PIPE, start_new_session=True)
    p.stdout.readline()
    os.killpg(p.pid, signal.SIGTERM)
    agent._insist(p.pid)
    assert p.wait(5) == -signal.SIGKILL
