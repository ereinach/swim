import json
import os
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from swim import agent, auth, history, store

REAL_WHICH = shutil.which
H = {"X-Swim": "1"}

# Claude Code as a step sees it: it notes what it was sent, then answers with what the test prepared.
FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "seen.jsonl"), "a") as f:
    f.write(json.dumps({"args": sys.argv[1:], "stdin": sys.stdin.read()}) + "\n")
failed = os.path.exists(os.path.join(here, "fails"))
answer = "Failed to authenticate." if failed else open(os.path.join(here, "answer")).read()
print(json.dumps({"type": "result", "result": answer, "is_error": failed, "session_id": "s-1", "usage": {}}))
'''
# The model's answer, in the tagged form DSPy asks for.
ANSWER = """<summary>
Built the landing page
and merged it.
</summary>

<decisions>
<item>
Plain HTML, no framework: the page is one screen.
</item>
<item>
Sign-ups go to a CSV for now.
</item>
</decisions>

<done>
<item>
Built `index.html` with the pitch and the form.
</item>
</done>

<ruled_out>
<item>
Not the form's script: sign-ups fail with it off too.
</item>
</ruled_out>
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command: it would be a real, billed call
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    monkeypatch.setattr(history, "_writing", set())
    store.init()
    return tmp_path


@pytest.fixture
def claude(home, monkeypatch):
    bin_dir = home / "bin"
    bin_dir.mkdir()
    exe = bin_dir / "claude"
    exe.write_text(FAKE_CLAUDE)
    exe.chmod(0o755)
    (bin_dir / "answer").write_text(ANSWER)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return bin_dir


def _calls(claude):
    seen = claude / "seen.jsonl"
    return [json.loads(line) for line in seen.read_text().splitlines()] if seen.exists() else []


def _settled(wid, tid, timeout=60):
    """Wait until the entry is written or has failed. DSPy takes seconds to import the first time."""
    end = time.time() + timeout
    while time.time() < end:
        if (wid, tid) not in history._writing and (store.get_thread(wid, tid).get("history") or {}).get("state") != "writing":
            return store.get_thread(wid, tid)
        time.sleep(0.05)
    raise AssertionError("the entry is still being written")


def _worked(wid="zero", text="Build the landing page\nOne page, the pitch, a sign-up form."):
    """A thread an agent answered in."""
    t = store.create_thread(wid, text)
    store.add_message(wid, t["id"], "Main", "agent", "Done: `index.html` holds the pitch and the form.")
    return store.update_thread(wid, t["id"], messages=[{**m, "pending": False} for m in store.get_thread(wid, t["id"])["messages"]])


def test_archiving_a_thread_writes_its_history(home, claude):
    from swim.server import app
    c = TestClient(app)
    t = _worked()
    path = f"/api/ws/zero/threads/{t['id']}"
    assert c.get("/api/ws/zero/history").json() == []
    assert c.patch(path, json={"archived": True}, headers=H).json()["history"] == {"state": "writing"}
    assert "history" not in _settled("zero", t["id"])

    file = home / "home" / "zero" / ".swim" / "history" / f"{t['id']}.md"
    text = file.read_text()
    assert text.startswith(f"# Build the landing page\n\n") and f"· thread `{t['id']}` · 2 messages\n\n" in text
    assert "Built the landing page and merged it.\n\n## Decisions\n- Plain HTML, no framework: the page is one screen.\n- Sign-ups go to a CSV for now.\n\n## Done\n- Built `index.html`" in text
    assert text.endswith("## Ruled out\n- Not the form's script: sign-ups fail with it off too.\n")  # so a later thread does not start there
    sent = _calls(claude)
    assert len(sent) == 1 and "One page, the pitch, a sign-up form." in sent[0]["stdin"] and "[Main, " in sent[0]["stdin"]
    assert sent[0]["args"][sent[0]["args"].index("--tools") + 1] == ""  # a model call, not an agent

    [e] = c.get("/api/ws/zero/history").json()
    assert e["thread"] == t["id"] and e["title"] == "Build the landing page" and e["state"] == "done"
    assert e["text"].startswith("Built the landing page and merged it.") and "## Decisions" in e["text"]
    assert "Build the landing page" in history.recent("zero") and f"`{t['id']}.md`" in history.recent("zero")
    assert f"- {e['at'][:10]} Build the landing page" in agent.system_prompt(store.workspace("zero"), 4747)

    # back in the inbox it leaves History; archived again with nothing new, its entry is kept as it is
    c.patch(path, json={"archived": False}, headers=H)
    assert c.get("/api/ws/zero/history").json() == [] and file.exists()
    c.patch(path, json={"archived": True}, headers=H)
    _settled("zero", t["id"])
    assert len(_calls(claude)) == 1 and len(c.get("/api/ws/zero/history").json()) == 1

    # more was said: the entry is written anew
    store.add_message("zero", t["id"], "You", "user", "Add a footer")
    store.add_message("zero", t["id"], "Main", "agent", "Footer added.")
    assert c.get("/api/ws/zero/history").json() == []
    c.patch(path, json={"archived": True}, headers=H)
    _settled("zero", t["id"])
    assert len(_calls(claude)) == 2 and "· 4 messages" in file.read_text() and "Footer added." in _calls(claude)[1]["stdin"]


def test_a_thread_no_agent_answered_in_gets_no_entry(home, claude):
    from swim.server import app
    c = TestClient(app)
    t = store.create_thread("zero", "Just a note to myself")
    store.update_thread("zero", t["id"], messages=[{**m, "pending": False} for m in t["messages"]])
    assert "history" not in c.patch(f"/api/ws/zero/threads/{t['id']}", json={"archived": True}, headers=H).json()
    assert c.get("/api/ws/zero/history").json() == [] and _calls(claude) == []
    assert c.post(f"/api/ws/zero/threads/{t['id']}/history", headers=H).status_code == 400


def test_an_entry_that_failed_can_be_written_again(home, claude):
    from swim.server import app
    c = TestClient(app)
    t = _worked()
    (claude / "fails").write_text("")
    c.patch(f"/api/ws/zero/threads/{t['id']}", json={"archived": True}, headers=H)
    assert _settled("zero", t["id"])["history"]["state"] == "failed"
    [e] = c.get("/api/ws/zero/history").json()
    assert e["state"] == "failed" and "Failed to authenticate" in e["error"] and e["title"] == "Build the landing page"
    assert store.get_thread("zero", t["id"])["archived"]  # the thread is archived all the same

    (claude / "fails").unlink()
    assert c.post(f"/api/ws/zero/threads/{t['id']}/history", headers=H).json() == {"ok": True}
    _settled("zero", t["id"])
    assert c.get("/api/ws/zero/history").json()[0]["state"] == "done"

    # Swim restarted while an entry was being written: it is not left "writing" for ever
    other = _worked(text="Pick a name")
    store.update_thread("zero", other["id"], archived=True, history={"state": "writing"})
    lost = next(e for e in c.get("/api/ws/zero/history").json() if e["thread"] == other["id"])
    assert lost["state"] == "failed" and "restarted" in lost["error"]


def test_history_is_newest_first_and_each_workspace_has_its_own(home, monkeypatch):
    monkeypatch.setattr(history, "compress", lambda ws, said: {"summary": f"About {ws['name']}.", "decisions": [], "done": ["It was done."]})
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    first, second = _worked(lambi, "First thing"), _worked(lambi, "Second thing")
    stamps = iter(["2026-01-05T10:00:00+01:00", "2026-03-09T10:00:00+01:00"])
    for t in (first, second):
        store.update_thread(lambi, t["id"], archived=True)
        monkeypatch.setattr(store, "now", lambda s=next(stamps): s)
        history.write(lambi, t["id"])
    assert [e["title"] for e in history.entries(lambi)] == ["Second thing", "First thing"]
    assert history.entries(lambi)[0]["text"] == "About Lambi.\n\n## Done\n- It was done.\n"  # no decision: no such heading
    assert history.entries("zero") == [] and history.recent("zero") == "(empty)"
    # Zero, which sees every project, is told where each one keeps its history
    assert "`history/` (its changelog" in agent.system_prompt(store.workspace("zero"), 4747)


def test_past_days_weeks_months_and_years_are_compacted_into_a_few_lines(home, monkeypatch):
    from datetime import date
    from swim.server import app
    monkeypatch.setattr(history, "compress", lambda ws, said: {"summary": "It was built.", "decisions": [], "done": []})
    asked = []
    def digest(ws, period, text, limit):
        asked.append(period)
        return [f"line {i} of {period}" for i in range(40)]  # a model that says too much is cut
    monkeypatch.setattr(history, "digest", digest)
    today = date(2026, 11, 12)  # a Thursday
    stamps = ["2025-06-03", "2026-10-05", "2026-11-03", "2026-11-04", "2026-11-10", "2026-11-10", "2026-11-12"]
    for i, day in enumerate(stamps):
        t = _worked(text=f"Thing {i}")
        store.update_thread("zero", t["id"], archived=True)
        monkeypatch.setattr(store, "now", lambda s=f"{day}T10:0{i}:00+01:00": s)
        history.write("zero", t["id"])

    # before the routine has run, every period shows what is inside it
    assert [(n["kind"], n["key"], n["lines"]) for n in history.overview("zero", today)] == [
        ("day", "2026-11-12", []), ("day", "2026-11-10", []), ("week", "2026-W45", []), ("month", "2026-10", []), ("year", "2025", [])]

    assert history.compact("zero", today) == 11  # 5 days, 3 weeks, 2 months, 1 year: not today, nor what is not over
    folder = home / "home" / "zero" / ".swim" / "history" / "digests"
    assert sorted(p.stem for p in folder.glob("*.md")) == ["2025", "2025-06", "2025-06-03", "2025-W23", "2026-10", "2026-10-05",
                                                         "2026-11-03", "2026-11-04", "2026-11-10", "2026-W41", "2026-W45"]
    for key, most in (("2026-11-10", 4), ("2026-W45", 6), ("2026-10", 10), ("2025", 26)):
        assert (folder / f"{key}.md").read_text().count("\n- ") == most
    assert (folder / "2026-11-10.md").read_text().startswith("# 2026-11-10\n\n2 threads · from `")
    assert history.compact("zero", today) == 0 and len(asked) == 11  # nothing changed: no model call
    assert len(history.entries("zero")) == 7  # the digests are not entries

    today_, tuesday, week, month, year = history.overview("zero", today)
    assert today_["label"] == "Today" and today_["lines"] == [] and today_["inside"][0]["kind"] == "entry"
    assert len(tuesday["lines"]) == 4 and [e["title"] for e in tuesday["inside"]] == ["Thing 5", "Thing 4"]
    assert week["label"] == "Week 45 · 2 Nov to 8 Nov" and len(week["lines"]) == 6 and [d["key"] for d in week["inside"]] == ["2026-11-04", "2026-11-03"]
    assert month["label"] == "October 2026" and len(month["lines"]) == 10 and month["inside"][0]["inside"][0]["title"] == "Thing 1"
    assert len(year["lines"]) == 26 and year["inside"][0]["key"] == "2025-06" and year["inside"][0]["inside"][0]["key"] == "2025-06-03"
    assert TestClient(app).get("/api/ws/zero/history/overview").status_code == 200
    assert "`digests/` holds each past day" in agent.system_prompt(store.workspace("zero"), 4747)

    # a thread that comes back to the inbox: its day is written anew, and so is what was made from it
    back = next(e for e in history.entries("zero") if e["title"] == "Thing 4")
    store.update_thread("zero", back["thread"], archived=False)
    assert history.compact("zero", today) == 1 and asked[-1] == "the day 2026-11-10"
    alone = next(e for e in history.entries("zero") if e["title"] == "Thing 0")
    store.update_thread("zero", alone["thread"], archived=False)
    assert history.compact("zero", today) == 0 and not list(folder.glob("2025*"))

    # the next Monday the week is over, and today has become a day like the others
    assert history.compact("zero", date(2026, 11, 16)) == 2 and asked[-2:] == ["the day 2026-11-12", "the week 2026-W46"]


def test_a_very_long_thread_is_read_by_its_start_and_its_end(home):
    t = _worked(text="Migrate the shop\n" + "a" * 9000)
    for i in range(20):
        store.add_message("zero", t["id"], "Main", "agent", f"step {i} " + "b" * 9000)
    store.add_message("zero", t["id"], "Main", "agent", "The last word.")
    said = history._discussion("zero", store.get_thread("zero", t["id"]))
    assert len(said) < history.START + history.END + 200 and "the middle of the conversation is left out" in said
    assert said.startswith("[You, ") and "Migrate the shop" in said[:60] and said.rstrip().endswith("The last word.")
    assert "a" * history.MESSAGE_MAX not in said  # one message is cut too


def test_an_agent_suggests_archiving_and_the_owner_does_it(home):
    said, achieved = agent.parse_archive("All done.\n\n```archive\nThe page is built\nand merged.\n```\n")
    assert said == "All done." and achieved == "The page is built and merged."
    assert agent.parse_archive("Still working.") == ("Still working.", None)

    t = store.create_thread("zero", "Build the page")
    done = agent._finish("zero", t["id"], "All done.\n\n```archive\nThe page is built.\n```")
    assert done["suggest_archive"] == "The page is built." and done["messages"][-1]["text"] == "All done."
    assert not done["archived"]  # suggested, not done: archiving is the owner's click

    # not while the thread still needs the owner, and not once the agent says something else
    blocked = agent._finish("zero", t["id"], "```plan\n- [!] choose a domain\n```\n```archive\nDone.\n```")
    assert "suggest_archive" not in blocked
    agent._finish("zero", t["id"], "```archive\nThe page is built.\n```")
    assert store.get_thread("zero", t["id"])["messages"][-1]["text"] == "The page is built."
    assert "suggest_archive" not in agent._finish("zero", t["id"], "One more thing to do.")

    told = agent.system_prompt(store.workspace("zero"), 4747, t)
    assert "```archive" in told and "do not archive the thread yourself" in told


def test_the_calls_to_tasks_an_agent_is_taught_run_unasked(monkeypatch):
    from swim import gate
    monkeypatch.setenv("SWIM_URL", "http://127.0.0.1:4747")
    head = """curl -s -H "X-Swim-Agent: $SWIM_AGENT" -H 'X-Swim: 1' -H 'Content-Type: application/json'"""
    bash = lambda c: gate.risk("Bash", {"command": c}, [])
    assert not bash(head + """ -X POST "$SWIM_URL/api/ws/lambi/records/task" -d '{"fields": {"title": "Call Marie"}}'""")
    assert not bash(head + """ -X PATCH "$SWIM_URL/api/ws/lambi/records/task/t-1a" -d '{"fields": {"status": "done"}}'""")
    assert "removes" in bash(head + ' -X DELETE "$SWIM_URL/api/ws/lambi/records/task/t-1a"')
    assert "not told to" in bash(head + ' -X POST "$SWIM_URL/api/ws/lambi/threads/t1/history"')


def test_a_thread_is_merged_by_its_own_agent_while_it_works_and_by_no_one_else(home, monkeypatch):
    from swim import permissions
    from swim.server import app
    c = TestClient(app)
    t, other = _worked(), _worked(text="Something else")
    monkeypatch.setattr(agent, "running", lambda thread: True)
    monkeypatch.setattr(store, "merge", lambda wid, tid: store.get_thread(wid, tid))
    path = f"/api/ws/zero/threads/{t['id']}/merge"
    assert c.post(path, headers=H).status_code == 400  # the owner's button waits for the agent to finish
    assert c.post(path, headers={**H, "X-Swim-Agent": permissions.badge("zero", other["id"])}).status_code == 403
    assert c.post(path, headers={**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}).status_code == 200


def test_an_agent_merges_a_sub_thread_of_its_own_into_its_thread(home, monkeypatch):
    from swim import permissions
    from swim.server import app
    c = TestClient(app)
    parent, other = _worked(), _worked(text="Something else")
    child = store.create_thread("zero", "A part", parent=parent["id"])
    running = {parent["id"]}
    monkeypatch.setattr(agent, "running", lambda thread: thread["id"] in running)
    monkeypatch.setattr(store, "merge", lambda wid, tid: store.get_thread(wid, tid))
    path = f"/api/ws/zero/threads/{child['id']}/merge"
    assert c.post(path, headers={**H, "X-Swim-Agent": permissions.badge("zero", other["id"])}).status_code == 403
    assert c.post(path, headers={**H, "X-Swim-Agent": permissions.badge("zero", parent["id"])}).status_code == 200


def test_a_look_into_the_past_is_shown_to_the_owner(home):
    t = store.create_thread("zero", "Tire kicking")
    past = str(store.state_dir("zero"))
    look = lambda tool, **inp: history.recalled("zero", tool, inp)
    assert look("Read", file_path=f"{past}/history/{t['id']}.md") == {"kind": "history", "thread": t["id"], "title": "Tire kicking"}
    assert look("Read", file_path=f"{past}/threads/{t['id']}.json")["kind"] == "conversation"
    assert look("Read", file_path=f"{past}/history/digests/2026-W46.md")["title"] == "2026-W46"
    assert look("Grep", pattern="merge", path=f"{past}/history")["title"] == "all entries"
    assert look("Bash", command=f'grep -ri merge "{past}/history/"')["kind"] == "history"
    assert look("Read", file_path=f"{past}/knowledge/project.md") is None
    assert look("Edit", file_path=f"{past}/history/{t['id']}.md") is None
    seen = look("Read", file_path=f"{past}/history/{t['id']}.md")
    now = store.create_thread("zero", "Pick up where we left off")
    store.update_thread("zero", now["id"], run={"recalled": [seen]})
    assert agent._finish("zero", now["id"], "Done.")["messages"][-1]["recalled"] == [seen]  # listed under the reply
