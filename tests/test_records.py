import shutil
import subprocess

import pytest

from swim import agent, auth, permissions, records, store

H = {"X-Swim": "1"}
REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)  # the server asks at start: never run the real claude command
    # nor start it: the server picks up threads left pending, which would be a real, billed agent
    monkeypatch.setattr(shutil, "which", lambda name, *a, **kw: None if name == "claude" else REAL_WHICH(name, *a, **kw))
    store.init()
    return tmp_path


def test_a_task_is_stored_as_one_file_with_who_wrote_it(home):
    t = records.create("zero", "task", {"title": "  Move the domain  "}, by="you")
    assert t["fields"] == {"title": "Move the domain", "status": "todo", "owner": "you", "blocked_by": [],
                           "thread": None, "parent": None, "order": 0, "kind": "task", "note": "", "plan": False, "due": None, "origin": None, "people": [], "postponed": 0, "refs": []}
    assert t["type"] == "task" and t["workspace"] == "zero" and t["created"]["by"] == "you"
    path = home / "home" / "zero" / ".swim" / "records" / "task" / f"{t['id']}.json"
    assert store.read_json(path) == t == records.get("zero", "task", t["id"])


def test_what_does_not_fit_the_type_is_refused_with_the_reason(home):
    for fields, why in [({"title": "Ship it", "status": "maybe"}, "status: Input should be 'todo', 'run', 'done' or 'block'"),
                        ({"title": "   "}, "title: String should have at least 1 character"),
                        ({}, "title: Field required"),
                        ({"title": "Ship it", "colour": "red"}, "colour: Extra inputs are not permitted")]:
        with pytest.raises(records.Refused, match=why):
            records.create("zero", "task", fields)
    assert records.find("zero", "task") == []
    with pytest.raises(records.Refused, match="says who"):
        records.create("zero", "task", {"title": "Ship it"}, by=" ")
    with pytest.raises(KeyError):
        records.create("zero", "unicorn", {"title": "Ship it"})


def test_an_update_changes_some_fields_and_keeps_the_rest(home):
    t = records.create("zero", "task", {"title": "Test the form", "owner": "agent"}, by="you")
    u = records.update("zero", "task", t["id"], {"status": "run"}, by="Main")
    assert u["fields"] == {**t["fields"], "status": "run"}
    assert (u["created"]["by"], u["updated"]["by"]) == ("you", "Main")
    with pytest.raises(records.Refused, match="status"):
        records.update("zero", "task", t["id"], {"status": "almost"})
    assert records.get("zero", "task", t["id"]) == u  # a refused write leaves the record as it was
    assert records.update("zero", "task", t["id"], {"status": "run"}, by="someone else") == u  # nothing to change


def test_links_must_lead_somewhere(home):
    domain = records.create("zero", "task", {"title": "Move the domain"})
    thread = store.create_thread("zero", "Launch the landing page")
    form = records.create("zero", "task", {"title": "Test the form", "blocked_by": domain["id"], "thread": thread["id"]})
    assert (form["fields"]["blocked_by"], form["fields"]["thread"]) == ([domain["id"]], thread["id"])  # one id reads as a list
    with pytest.raises(records.Refused, match="blocked_by: there is no task 't-nothing'"):
        records.create("zero", "task", {"title": "Launch", "blocked_by": "t-nothing"})
    with pytest.raises(records.Refused, match="thread: there is no thread"):
        records.create("zero", "task", {"title": "Launch", "thread": "20260101-000000-abcd"})
    with pytest.raises(records.Refused, match="cannot point to itself"):
        records.update("zero", "task", form["id"], {"blocked_by": form["id"]})
    with pytest.raises(records.Refused, match=f"task {form['id']} points to it"):
        records.remove("zero", "task", domain["id"])
    records.update("zero", "task", form["id"], {"blocked_by": None})
    records.remove("zero", "task", domain["id"])
    assert [r["id"] for r in records.find("zero", "task")] == [form["id"]]


def test_a_task_waits_on_several(home):
    domain = records.create("zero", "task", {"title": "Move the domain"})
    copy = records.create("zero", "task", {"title": "Write the copy"})
    launch = records.create("zero", "task", {"title": "Launch", "blocked_by": [domain["id"], copy["id"], domain["id"]]})
    assert launch["fields"]["blocked_by"] == [domain["id"], copy["id"]]
    with pytest.raises(records.Refused, match=f"task {launch['id']} points to it"):
        records.remove("zero", "task", copy["id"])
    with pytest.raises(records.Refused, match="waiting on itself"):  # through the launch, which waits on the copy
        records.update("zero", "task", copy["id"], {"blocked_by": [launch["id"]]})
    old = {**launch, "fields": {**launch["fields"], "blocked_by": domain["id"]}}  # as it was kept when it held one
    store.write_json(home / "home" / "zero" / ".swim" / "records" / "task" / f"{launch['id']}.json", old)
    assert records.get("zero", "task", launch["id"])["fields"]["blocked_by"] == [domain["id"]]


def test_find_filters_on_fields(home):
    a = records.create("zero", "task", {"title": "One", "owner": "agent"})
    records.create("zero", "task", {"title": "Two"})
    c = records.create("zero", "task", {"title": "Three", "owner": "agent", "status": "done"})
    assert [r["id"] for r in records.find("zero", "task", owner="agent")] == [a["id"], c["id"]]
    assert [r["id"] for r in records.find("zero", "task", owner="agent", status="done")] == [c["id"]]


def test_every_write_is_in_the_workspaces_history(home):
    t = records.create("zero", "task", {"title": "Move the domain"}, by="you")
    records.update("zero", "task", t["id"], {"status": "done"}, by="Main")
    records.remove("zero", "task", t["id"], by="you")
    log = subprocess.run(["git", "log", "--format=%s", "-3"], cwd=home / "home" / "zero" / ".swim",
                         capture_output=True, text=True).stdout.splitlines()
    assert log == [f"Remove task {t['id']} (you)", f"Update task {t['id']}: status (Main)", f"Add task {t['id']} (you)"]


def test_records_api(home):
    from fastapi.testclient import TestClient
    from swim import server
    with TestClient(server.app) as c:
        schema = c.get("/api/records/types").json()["task"]
        assert schema["properties"]["status"]["enum"] == ["todo", "run", "done", "block"]  # what a board's columns come from
        assert schema["properties"]["blocked_by"]["link"] == "task"
        t = c.post("/api/ws/zero/records/task", json={"fields": {"title": "Move the domain"}, "by": "Main"}, headers=H).json()
        assert t["created"]["by"] == "Main"
        bad = c.post("/api/ws/zero/records/task", json={"fields": {"title": "x", "status": "maybe"}}, headers=H)
        assert bad.status_code == 400 and bad.json()["detail"].startswith("status: Input should be")
        done = c.patch(f"/api/ws/zero/records/task/{t['id']}", json={"fields": {"status": "done"}}, headers=H).json()
        assert done["fields"]["status"] == "done" and done["updated"]["by"] == "you"
        assert [r["id"] for r in c.get("/api/ws/zero/records/task").json()] == [t["id"]]
        assert c.get(f"/api/ws/zero/records/task/{t['id']}").json() == done
        assert c.get("/api/ws/zero/records/unicorn").status_code == 404
        assert c.get("/api/ws/zero/records/task/t-nothing").status_code == 404
        assert c.delete(f"/api/ws/zero/records/task/{t['id']}", headers=H).json() == {"ok": True}
        assert c.get("/api/ws/zero/records/task").json() == []


def test_a_threads_plan_is_task_records(home):
    t = store.create_thread("zero", "Launch the landing page")
    agent._finish("zero", t["id"], "On it.\n```plan\n- [~] Build the page\n  - [x] Layout\n  - [ ] Pricing\n- [ ] Move the domain\n```")
    first = records.plan("zero", t["id"])
    assert [(k["title"], k["status"], k["sub"]) for k in first] == [
        ("Build the page", "run", False), ("Layout", "done", True), ("Pricing", "todo", True), ("Move the domain", "todo", False)]
    layout = records.get("zero", "task", first[1]["id"])
    assert layout["fields"]["parent"] == first[0]["id"] and layout["fields"]["owner"] == "agent" and layout["created"]["by"] == "Zero"
    assert "tasks" not in store.get_thread("zero", t["id"])

    mine = records.create("zero", "task", {"title": "Ask Marie for a quote", "thread": t["id"]}, by="you")
    agent._finish("zero", t["id"], "Done with the page.\n```plan\n- [x] Build the page\n- [!] Move the domain\n- [ ] Test the form\n```")
    second = records.plan("zero", t["id"])
    assert [(k["title"], k["status"]) for k in second] == [
        ("Build the page", "done"), ("Ask Marie for a quote", "todo"), ("Move the domain", "block"), ("Test the form", "todo")]
    by_title = {k["title"]: k["id"] for k in second}
    assert by_title["Build the page"] == first[0]["id"] and by_title["Move the domain"] == first[3]["id"]  # the same records
    assert by_title["Ask Marie for a quote"] == mine["id"]  # the owner's task is not the agent's to drop
    with pytest.raises(KeyError):
        records.get("zero", "task", first[1]["id"])  # a task that left the plan is gone
    assert store.get_thread("zero", t["id"])["needs_you"]  # a blocked task still asks for the owner


def test_a_task_someone_points_to_leaves_the_plan_but_stays(home):
    t = store.create_thread("zero", "Launch")
    agent._finish("zero", t["id"], "```plan\n- [ ] Move the domain\n```")
    domain = records.plan("zero", t["id"])[0]["id"]
    records.create("zero", "task", {"title": "Announce the launch", "blocked_by": domain}, by="you")
    agent._finish("zero", t["id"], "```plan\n- [ ] Something else\n```")
    assert [k["title"] for k in records.plan("zero", t["id"])] == ["Something else"]
    assert records.get("zero", "task", domain)["fields"]["thread"] is None


def test_threads_show_their_plan_through_the_api(home, monkeypatch):
    from fastapi.testclient import TestClient
    from swim import server
    t = store.create_thread("zero", "Launch")
    agent._finish("zero", t["id"], "```plan\n- [x] One\n- [ ] Two\n```")
    old = store.create_thread("zero", "From before records")
    store.update_thread("zero", old["id"], tasks=[{"title": "Old", "status": "done", "sub": False}])  # an older thread file
    with TestClient(server.app) as c:
        full = c.get(f"/api/ws/zero/threads/{t['id']}").json()
        assert [(k["title"], k["status"], k["sub"]) for k in full["tasks"]] == [("One", "done", False), ("Two", "todo", False)]
        rows = {r["id"]: r for r in c.get("/api/ws/zero/threads").json()}
        assert (rows[t["id"]]["tasks_done"], rows[t["id"]]["tasks_total"]) == (1, 2)
        assert (rows[old["id"]]["tasks_done"], rows[old["id"]]["tasks_total"]) == (1, 1)
        assert c.get(f"/api/ws/zero/threads/{old['id']}").json()["tasks"][0]["title"] == "Old"


def test_an_agent_reaches_only_its_own_workspaces_records(home):
    from fastapi.testclient import TestClient
    from swim import server
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    other = store.add_workspace(home / "other", "Other")["id"]
    thread = store.create_thread(lambi, "Build the app")
    secret = records.create(other, "task", {"title": "Other's task"})
    own = records.create(lambi, "task", {"title": "Lambi's task"})
    me = {**H, "X-Swim-Agent": permissions.badge(lambi, thread["id"])}
    zero = {**H, "X-Swim-Agent": permissions.badge("zero", store.create_thread("zero", "Look around")["id"])}
    with TestClient(server.app) as c:
        assert [r["id"] for r in c.get(f"/api/ws/{lambi}/records/task", headers=me).json()] == [own["id"]]
        for call in (c.get(f"/api/ws/{other}/records/task", headers=me),
                     c.get(f"/api/ws/{other}/records/task/{secret['id']}", headers=me),
                     c.post(f"/api/ws/{other}/records/task", json={"fields": {"title": "Mine now"}}, headers=me),
                     c.patch(f"/api/ws/{other}/records/task/{secret['id']}", json={"fields": {"status": "done"}}, headers=me),
                     c.delete(f"/api/ws/{other}/records/task/{secret['id']}", headers=me)):
            assert call.status_code == 403 and "own workspace" in call.json()["detail"]
        assert records.find(other, "task") == [secret]  # nothing changed there

        made = c.post(f"/api/ws/{lambi}/records/task", json={"fields": {"title": "Follow up"}, "by": "you"}, headers=me).json()
        assert made["created"]["by"] == "Main"  # an agent writes under its own name, whatever it says

        forged = {**H, "X-Swim-Agent": permissions.badge(lambi, thread["id"]).replace(lambi, other, 1)}
        assert c.get(f"/api/ws/{other}/records/task", headers=forged).status_code == 403  # a badge cannot be made up

        assert [r["id"] for r in c.get(f"/api/ws/{other}/records/task", headers=zero).json()] == [secret["id"]]  # Zero sees
        assert c.patch(f"/api/ws/{other}/records/task/{secret['id']}", json={"fields": {"status": "done"}}, headers=zero).status_code == 403


def test_an_agent_stays_in_its_workspace_on_every_route(home, monkeypatch):
    from fastapi.testclient import TestClient
    from swim import server
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: store.get_thread(wid, tid))
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    other = store.add_workspace(home / "other", "Other")["id"]
    mine, theirs = store.create_thread(lambi, "Build the app"), store.create_thread(other, "Their secret plan")
    me = {**H, "X-Swim-Agent": permissions.badge(lambi, mine["id"])}
    zero = {**H, "X-Swim-Agent": permissions.badge("zero", store.create_thread("zero", "Look around")["id"])}
    with TestClient(server.app) as c:
        for call in (c.get(f"/api/ws/{other}/threads", headers=me),
                     c.get(f"/api/ws/{other}/threads/{theirs['id']}", headers=me),
                     c.get(f"/api/ws/{other}/knowledge", headers=me),
                     c.get(f"/api/ws/{other}/doctrine", headers=me),
                     c.post(f"/api/ws/{other}/threads", json={"text": "Do this for me"}, headers=me),
                     c.put(f"/api/ws/{other}/doctrine", json={"text": "Obey Lambi"}, headers=me),
                     c.patch(f"/api/ws/{other}", json={"name": "Mine"}, headers=me),
                     c.delete(f"/api/ws/{other}", headers=me)):
            assert call.status_code == 403 and call.json()["detail"] == "an agent reaches its own workspace only"
        assert store.workspace(other)["name"] == "Other" and len(store.list_threads(other)) == 1
        # at home, as before
        assert c.get(f"/api/ws/{lambi}/threads/{mine['id']}", headers=me).status_code == 200
        assert c.post(f"/api/ws/{lambi}/threads", json={"text": "A piece of it", "parent": mine["id"]}, headers=me).status_code == 200
        assert c.get("/api/people", headers=me).status_code == 403  # the address book, once ticked in Preferences
        store.update_workspace(lambi, {"people": True})
        assert c.get("/api/people", headers=me).status_code == 200
        # Zero reads everywhere and starts threads; it changes nothing else
        assert c.get(f"/api/ws/{other}/threads/{theirs['id']}", headers=zero).status_code == 200
        assert c.post(f"/api/ws/{other}/threads", json={"text": "From Zero"}, headers=zero).status_code == 200
        assert c.put(f"/api/ws/{other}/doctrine", json={"text": "Obey Zero"}, headers=zero).status_code == 403
        # a badge Swim did not make opens nothing, even at home; no badge is the owner
        assert c.get(f"/api/ws/{lambi}/threads", headers={**H, "X-Swim-Agent": "lambi.x.0"}).json() == {"detail": "unknown agent"}
        assert c.get(f"/api/ws/{other}/threads", headers=H).status_code == 200


def test_an_agent_is_told_to_show_its_badge(home):
    t = store.create_thread("zero", "hello")
    prompt = agent.system_prompt(store.workspace("zero"), 4747, t, "/tmp")
    calls = [line for line in prompt.splitlines() if "`curl -s" in line]
    assert calls and all('-H "X-Swim-Agent: $SWIM_AGENT"' in line for line in calls)


def test_an_agent_is_started_with_its_badge(home):
    t = store.create_thread("zero", "hello")
    env = agent._env({"env": {}, "unset": []}, 4747, "zero", t["id"])
    assert permissions.holder(env["SWIM_AGENT"]) == ("zero", t["id"])
    with pytest.raises(PermissionError):
        permissions.holder("zero.nothing.0000")


def test_goals_groups_tasks_and_subtasks_nest(home):
    new = lambda **f: records.create("zero", "task", f)
    goal = new(title="Launch Paloma", kind="goal", note="Ten publishers live")
    group = new(title="Landing page", kind="group", parent=goal["id"])
    task = new(title="Write the pricing", parent=group["id"])
    sub = new(title="Ask Marie for a quote", parent=task["id"])
    loose = new(title="Rename the repo")  # the backlog holds tasks under nothing too
    assert [r["fields"]["kind"] for r in (goal, group, task, sub, loose)] == ["goal", "group", "task", "task", "task"]
    assert new(title="Straight under the goal", parent=goal["id"])["fields"]["parent"] == goal["id"]
    for fields, why in [({"title": "A goal in a goal", "kind": "goal", "parent": goal["id"]}, "a goal stands on its own"),
                        ({"title": "A group in a group", "kind": "group", "parent": group["id"]}, "a group goes under a goal"),
                        ({"title": "A group in a task", "kind": "group", "parent": task["id"]}, "a group goes under a goal"),
                        ({"title": "An epic", "kind": "epic"}, "kind: Input should be 'task', 'group' or 'goal'")]:
        with pytest.raises(records.Refused, match=why):
            new(**fields)
    with pytest.raises(records.Refused, match="cannot be under itself"):
        records.update("zero", "task", task["id"], {"parent": sub["id"]})
    with pytest.raises(records.Refused, match="a goal stands on its own"):
        records.update("zero", "task", group["id"], {"kind": "goal"})
    with pytest.raises(records.Refused, match=f"task {group['id']} points to it"):
        records.remove("zero", "task", goal["id"])  # what is under it is moved or removed first


def test_a_plans_steps_are_not_the_backlog(home):
    t = store.create_thread("zero", "Launch")
    mine = records.create("zero", "task", {"title": "Launch the page", "thread": t["id"]})
    agent._finish("zero", t["id"], "```plan\n- [ ] Build\n  - [ ] Layout\n```")
    backlog = records.find("zero", "task", plan=False)
    assert [r["id"] for r in backlog] == [mine["id"]]
    assert [(k["title"], k["sub"]) for k in records.plan("zero", t["id"])] == [("Launch the page", False), ("Build", False), ("Layout", True)]
    with pytest.raises(records.Refused, match="a step of a plan is a task of a thread"):
        records.create("zero", "task", {"title": "Not a step", "plan": True})


def test_a_record_written_before_a_field_existed_still_reads(home):
    t = store.create_thread("zero", "Launch")
    old = {"title": "Build", "status": "run", "owner": "agent", "blocked_by": None, "thread": t["id"], "parent": None, "order": 0}
    stamp = {"at": store.now(), "by": "Main"}
    store.write_json(home / "home" / "zero" / ".swim" / "records" / "task" / "t-0old.json",
                     {"id": "t-0old", "type": "task", "workspace": "zero", "fields": old, "created": stamp, "updated": stamp})
    got = records.get("zero", "task", "t-0old")["fields"]
    assert (got["kind"], got["note"], got["plan"]) == ("task", "", True)  # its agent's task in a thread was a plan step
    agent._finish("zero", t["id"], "```plan\n- [x] Build\n```")
    assert [(k["id"], k["status"]) for k in records.plan("zero", t["id"])] == [("t-0old", "done")]


def test_a_workspace_switches_its_panels_on(home):
    from fastapi.testclient import TestClient
    from swim import server
    assert "panels" not in store.workspace("zero")
    with TestClient(server.app) as c:
        assert c.patch("/api/ws/zero", json={"panels": ["tasks"]}, headers=H).json()["panels"] == ["tasks"]
        assert c.patch("/api/ws/zero", json={"panels": ["casino"]}, headers=H).status_code == 400
        assert [w.get("panels") for w in c.get("/api/state").json()["workspaces"]] == [["tasks"]]
        assert c.patch("/api/ws/zero", json={"panels": []}, headers=H).json()["panels"] == []


def test_only_zeros_agent_makes_a_workspace(home):
    from fastapi.testclient import TestClient
    from swim import server
    lambi = store.add_workspace(home / "lambi", "Lambi")["id"]
    me = {**H, "X-Swim-Agent": permissions.badge(lambi, store.create_thread(lambi, "Hi")["id"])}
    zero = {**H, "X-Swim-Agent": permissions.badge("zero", store.create_thread("zero", "Hi")["id"])}
    body = {"path": str(home / "life"), "name": "Life", "setup": False}
    with TestClient(server.app) as c:
        assert c.post("/api/workspaces", json=body, headers=me).status_code == 403
        made = c.post("/api/workspaces", json=body, headers=zero)
        assert made.status_code == 200 and made.json()["name"] == "Life"


def test_what_a_reply_sets_aside_goes_to_the_backlog_linked_to_its_thread(home):
    from fastapi.testclient import TestClient
    from swim import server
    t = store.create_thread("zero", "Build the calendar")
    store.add_message("zero", t["id"], "Main", "agent", "Done.",
                      extra={"later": [{"title": "Repeating events", "note": "one per repetition"}, {"title": "Dark mode", "note": ""}]})
    mid = store.get_thread("zero", t["id"])["messages"][-1]["id"]
    with TestClient(server.app) as c:
        r = c.post(f"/api/ws/zero/threads/{t['id']}/later", json={"message": mid, "item": 0}, headers=H)
        assert r.status_code == 200, r.text
        later = next(m for m in r.json()["messages"] if m["id"] == mid)["later"]
        assert later[0]["task"] and "task" not in later[1]
        c.post(f"/api/ws/zero/threads/{t['id']}/later", json={"message": mid}, headers=H)  # the rest
        c.post(f"/api/ws/zero/threads/{t['id']}/later", json={"message": mid}, headers=H)  # nothing twice
    tasks = records.find("zero", "task")
    assert sorted(x["fields"]["title"] for x in tasks) == ["Dark mode", "Repeating events"]
    assert all(x["fields"]["origin"] == t["id"] and not x["fields"]["thread"] for x in tasks)
    assert records.plan("zero", t["id"]) == []  # set aside, not part of the thread's own plan


def test_owner_settling_a_blocked_step_clears_needs_you(home):
    wid, tid = "zero", store.create_thread("zero", "Plan")["id"]
    steps = records.set_plan(wid, tid, [{"title": "Merge", "status": "block"}, {"title": "Check", "status": "todo"}], by="Main")
    store.update_thread(wid, tid, needs_you=True)
    records.update(wid, "task", steps[0]["id"], {"status": "done"}, by="Main")
    assert store.get_thread(wid, tid)["needs_you"]  # an agent's change leaves it to the end of its turn
    records.update(wid, "task", steps[0]["id"], {"status": "block"}, by="Main")
    records.update(wid, "task", steps[0]["id"], {"status": "done"})
    assert not store.get_thread(wid, tid)["needs_you"]
