"""leftover.py: what threads' agents left running, listed and stopped on the owner's click."""
import os
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from swim import leftover, mailsort, permissions, store
from test_swim import home  # noqa: F401  (the fixture)

H = {"X-Swim": "1"}
linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="read from /proc")


def _tagged(wid, tid):
    """A process as an agent's run would leave it: its tag in its environment, and a child of its own."""
    env = {**os.environ, "SWIM_WS": wid, "SWIM_THREAD": tid}
    return subprocess.Popen(["sh", "-c", "sleep 60 & sleep 60"], env=env)


@linux
def test_a_thread_at_rest_has_what_it_left_listed_and_stopped(home):
    wid = store.add_workspace(home / "lambi", "Lambi")["id"]
    t = store.create_thread(wid, "Run the experiment")
    proc = _tagged(wid, t["id"])
    try:
        time.sleep(0.3)
        got = [x for x in leftover.left(wid) if x["thread"] == t["id"]]
        assert len(got) == 1 and got[0]["pid"] == proc.pid and got[0]["count"] == 3  # sh, and its two sleeps under it
        assert got[0]["title"] == "Run the experiment"
        assert [x["pid"] for x in leftover.left(None) if x["thread"] == t["id"]] == [proc.pid]  # Zero sees every workspace's
        assert "pid %d" % proc.pid in leftover.prompt(wid, t["id"])  # its agent is told at its next turn
        with store.lock:
            th = store.get_thread(wid, t["id"])
            th["run"] = {"pid": 1}
            store.save_thread(th)
        assert not [x for x in leftover.left(wid) if x["thread"] == t["id"]]  # at work: its turn's own
        with store.lock:
            th = store.get_thread(wid, t["id"])
            th["run"] = None
            store.save_thread(th)
        c = TestClient(__import__("swim.server", fromlist=["app"]).app, base_url="http://127.0.0.1")
        agent = {**H, "X-Swim-Agent": permissions.badge(wid, t["id"])}
        assert c.post(f"/api/ws/{wid}/leftovers/{proc.pid}/stop", headers=agent).status_code == 403
        assert c.post(f"/api/ws/{wid}/leftovers/{os.getpid()}/stop", headers=H).status_code == 404  # never another process
        r = c.post(f"/api/ws/{wid}/leftovers/{proc.pid}/stop", headers=H)
        assert r.status_code == 200 and r.json()["stopped"] == 3
        proc.wait(5)
        assert not [x for x in leftover.left(wid) if x["thread"] == t["id"]]
    finally:
        if proc.poll() is None:
            proc.kill()


def test_ps_is_read_on_a_mac(monkeypatch):
    """macOS has no /proc: `ps -E` gives each environment after its command, a second `ps` the command alone."""
    tagged = " 101 /usr/bin/python3 lab.py PATH=/usr/bin SWIM_WS=lambi SWIM_THREAD=20261221-171002-cd73 HOME=/x\n 102 zsh HOME=/x\n"
    plain = " 101   1 2048     01-02:03:04 S /usr/bin/python3 lab.py\n 102   1 1024 05:00 S zsh\n"
    monkeypatch.setattr(leftover.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, tagged if "-Eww" in cmd else plain))
    got = leftover._ps()
    assert [(p["pid"], p["ws"], p["thread"], p["command"], p["rss"]) for p in got] == [
        (101, "lambi", "20261221-171002-cd73", "/usr/bin/python3 lab.py", 2048 * 1024)]
    assert abs(time.time() - got[0]["start"] - (86400 + 2 * 3600 + 3 * 60 + 4)) < 5
    assert leftover._seconds("05:00") == 300


def test_mail_sort_keeps_two_workers_at_most(monkeypatch):
    monkeypatch.setattr(mailsort.os, "process_cpu_count", lambda: 8, raising=False)
    assert mailsort.cores() == 2
    monkeypatch.setattr(mailsort.os, "process_cpu_count", lambda: 2, raising=False)
    assert mailsort.cores() == 1
