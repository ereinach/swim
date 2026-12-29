import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from swim import agent, agents, gate, lessons, store
from test_swim import H, _wait_idle, fake_claude, home  # noqa: F401  (fixtures)

SKILL = "---\nname: Cold email\ndescription: Write a first email to a stranger\n---\n\nKeep it under 90 words.\n"


@pytest.fixture
def lambi(home):
    return store.add_workspace(home / "lambi", "Lambi")["id"]


def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buf.getvalue()


def test_header_is_read_and_written_back():
    meta, body = agents.parse("---\nname: geo-content\ndescription: >\n  Rates content\n  for AI search\ntools: Read, Grep\n---\n\nYou rate pages.\n")
    assert meta == {"name": "geo-content", "description": "Rates content for AI search", "tools": "Read, Grep"}
    assert body == "You rate pages."
    assert agents.parse(agents.render({"name": "Ed", "description": "Edits: copy, and more", "model": ""}, "Be brief."))[0] == {"name": "Ed", "description": "Edits: copy, and more"}
    assert agents.parse("No header here") == ({}, "No header here")


def test_an_agent_is_general_or_of_one_workspace(lambi):
    agents.create(lambi, "Copy Editor", "Edits copy", "Cut every spare word.", scope="global")
    agents.create(lambi, "Scout", "Finds leads", scope="workspace")
    assert [(a["id"], a["scope"]) for a in agents.listing(lambi)] == [("copy-editor", "global"), ("scout", "workspace")]
    assert [a["id"] for a in agents.listing("zero")] == ["copy-editor"]  # a workspace agent works only there
    assert (store.state_dir("zero") / "agents" / "copy-editor" / "agent.md").is_file()
    with pytest.raises(ValueError):
        agents.create(lambi, "copy editor", scope="global")  # the same id
    with pytest.raises(ValueError):
        agents.create(lambi, "Main")
    with pytest.raises(KeyError):
        agents.get("zero", "scout")
    with pytest.raises(KeyError):
        agents.get(lambi, "../knowledge")


def test_a_workspace_agent_wins_and_moving_changes_its_scope(lambi):
    agents.create(lambi, "Editor", "the general one", scope="global")
    (store.state_dir(lambi) / "agents" / "editor" / "notes").mkdir(parents=True)  # what it learned about this project
    (store.state_dir(lambi) / "agents" / "editor" / "notes" / "client.md").write_text("Acme likes tables\n")
    assert agents.view(lambi, "editor")["here"]["notes"] == [{"name": "client.md", "size": 18}]
    moved = agents.update(lambi, "editor", {"scope": "workspace", "description": "ours now"})
    assert (moved["scope"], moved["description"], moved["here"]) == ("workspace", "ours now", None)
    assert moved["notes"] == [{"name": "client.md", "size": 18}]  # its project notes joined its folder
    assert agents.listing("zero") == []
    assert agents.update(lambi, "editor", {"scope": "global"})["scope"] == "global"
    assert [a["id"] for a in agents.listing("zero")] == ["editor"]
    agents.delete(lambi, "editor")
    assert agents.listing(lambi) == []


def test_skills_are_added_listed_adopted_and_removed(lambi, monkeypatch):
    agents.create(lambi, "Writer")
    s = agents.put_skill(lambi, "writer", "cold-email.md", SKILL.encode())
    assert (s["id"], s["name"], s["description"]) == ("cold-email", "Cold email", "Write a first email to a stranger")
    z = _zip({"deck/SKILL.md": "# Decks\nOne idea per slide.\n", "deck/examples/good.md": "x", "__MACOSX/deck/._x": "junk"})
    s = agents.put_skill(lambi, "", "deck.zip", z, scope="global")  # into the library
    assert (s["id"], s["files"], s["description"]) == ("deck", 2, "Decks")
    # an agent's skill goes to the library (this workspace's, for a workspace agent), and on its list
    assert [(x["id"], x["scope"]) for x in agents.library(lambi)] == [("cold-email", "workspace"), ("deck", "global")]
    assert not (store.state_dir(lambi) / "agents" / "writer" / "skills").exists()
    assert "skills: cold-email" in (store.state_dir(lambi) / "agents" / "writer" / "agent.md").read_text()
    agents.adopt(lambi, "writer", "deck")  # put on its list: no copy
    assert [x["id"] for x in agents.view(lambi, "writer")["skills"]] == ["cold-email", "deck"]
    with pytest.raises(ValueError):
        agents.adopt(lambi, "writer", "deck")
    agents.remove_skill(lambi, "writer", "cold-email")  # off its list, still in the library
    assert [x["id"] for x in agents.view(lambi, "writer")["skills"]] == ["deck"]
    assert "cold-email" in {x["id"] for x in agents.library(lambi)}
    with pytest.raises(ValueError):
        agents.put_skill(lambi, "writer", "evil.zip", _zip({"SKILL.md": "x", "../../doctrine.md": "pwned"}))
    with pytest.raises(ValueError):
        agents.put_skill(lambi, "writer", "empty.zip", _zip({"readme.md": "x"}))

    monkeypatch.setattr(agents, "fetch", lambda url: ("cold-email.md", SKILL.encode()))
    s = agents.put_skill(lambi, "writer", url="https://example.com/cold-email/SKILL.md")
    assert s["source"] == "https://example.com/cold-email/SKILL.md"


def test_skills_an_agent_kept_in_its_folder_move_into_the_library(lambi):
    """Before the library held them all, an agent kept copies in its own `skills/`: they move there once, on its list."""
    agents.create(lambi, "Writer", scope="global")
    agents.create(lambi, "Editor")
    agents.put_skill(lambi, "", "deck.md", b"# Decks\n", scope="global")
    zero, here = store.state_dir("zero"), store.state_dir(lambi)
    for folder, sid, text in [(zero / "agents" / "writer", "deck", "# Decks\n"), (zero / "agents" / "writer", "cold-email", SKILL),
                              (here / "agents" / "editor", "deck", "# Other decks\n")]:
        (folder / "skills" / sid).mkdir(parents=True)
        (folder / "skills" / sid / "SKILL.md").write_text(text)
    assert set(agents.migrate()) == {"writer", "editor"}
    assert agents.migrate() == []  # once
    assert [s["id"] for s in agents.view(lambi, "writer")["skills"]] == ["cold-email", "deck"]  # the same deck: kept once
    assert (zero / "skills" / "cold-email" / "SKILL.md").read_text() == SKILL
    ed = agents.view(lambi, "editor")["skills"]  # another deck of that id, in its own library: there is none yet, so it keeps the name
    assert [(s["id"], s["scope"]) for s in ed] == [("deck", "workspace")]
    assert not (zero / "agents" / "writer" / "skills").exists() and not (here / "agents" / "editor" / "skills").exists()
    (here / "agents" / "editor" / "skills" / "deck").mkdir(parents=True)  # again, now that its library holds one that differs
    (here / "agents" / "editor" / "skills" / "deck" / "SKILL.md").write_text("# Third decks\n")
    agents.migrate()
    assert [s["id"] for s in agents.view(lambi, "editor")["skills"]] == ["deck", "editor-deck"]
    assert "name: editor-deck" in (here / "skills" / "editor-deck" / "SKILL.md").read_text()


def test_an_agent_improves_its_skill_in_the_library_and_can_undo_it(lambi):
    agents.create(lambi, "Writer", scope="global")
    agents.put_skill(lambi, "writer", "cold-email.md", SKILL.encode())
    lib = store.state_dir("zero") / "skills" / "cold-email" / "SKILL.md"
    assert lib.parent.parent in agents.folders(lambi, "writer")  # within its reach to write
    before = agents.mark(lambi, "writer")
    lib.write_text(SKILL + "\nNever open with the weather.\n")
    files, commits = agents.learned(lambi, "writer", before, "An email", "never open with the weather")
    assert files == ["library: skills/cold-email/SKILL.md"] and [c["where"] for c in commits] == ["skill:cold-email"]
    change = next(h for h in agents.history(lambi, "writer") if h["what"].startswith("Writer learned"))
    assert (change["where"], change["files"]) == ("skill:cold-email", ["skills/cold-email/SKILL.md"])
    agents.undo(lambi, "writer", change["id"], change["where"])
    assert lib.read_text() == SKILL


def test_github_pages_are_fetched_as_plain_files():
    raw = "https://raw.githubusercontent.com/acme/skills"
    assert agents._raw("https://github.com/acme/skills/blob/main/pdf/SKILL.md") == f"{raw}/main/pdf/SKILL.md"
    assert agents._raw("https://github.com/acme/skills/tree/main/pdf") == f"{raw}/main/pdf/SKILL.md"
    assert agents._raw("https://github.com/acme/skills") == f"{raw}/HEAD/SKILL.md"
    assert agents._raw("https://example.com/a.md") == "https://example.com/a.md"
    with pytest.raises(ValueError):
        agents.fetch("file:///etc/passwd")


def test_claude_code_agents_are_imported_as_copies(lambi, home, monkeypatch):
    monkeypatch.setenv("HOME", str(home / "me"))
    src = home / "me" / ".claude" / "agents"
    src.mkdir(parents=True)
    (src / "geo-content.md").write_text("---\nname: geo-content\ndescription: Rates content\ntools: Read\nmodel: sonnet\n---\n\nYou rate pages.\n")
    found = agents.importable(lambi)
    assert [(x["id"], x["have"]) for x in found] == [("geo-content", False)]
    a = agents.import_claude(lambi, [found[0]["path"]], "global")[0]
    assert (a["name"], a["description"], a["instructions"], a["model"], a["scope"]) == ("geo-content", "Rates content", "You rate pages.", "", "global")
    assert agents.importable(lambi)[0]["have"]
    with pytest.raises(KeyError):
        agents.import_claude(lambi, ["/etc/passwd"])
    whole = _zip({"agent.md": "---\nname: Deck Maker\n---\nMake decks.", "cheatsheet.md": "Six slides.", "skills/deck/SKILL.md": "# Decks", "secrets.json": "{}"})
    a = agents.import_file(lambi, "deck-maker.zip", whole)
    assert (a["id"], a["cheatsheet"], [s["id"] for s in a["skills"]]) == ("deck-maker", "Six slides.", ["deck"])
    assert not (store.state_dir(lambi) / "agents" / "deck-maker" / "secrets.json").exists()


def test_a_specialist_is_told_who_it_is_and_main_who_they_are(lambi):
    agents.create(lambi, "Writer", "Writes cold emails", "Write like a person.", scope="global")
    agents.put_skill(lambi, "writer", "cold-email.md", SKILL.encode())
    agents.put_skill(lambi, "", "deck.md", b"# Decks\nOne idea per slide.\n")
    ws = store.workspace(lambi)
    main = agent.system_prompt(ws, 4747)
    assert main.startswith('You are Main, the main agent of the "Lambi" workspace')
    assert "- Writer (`writer`, general): Writes cold emails" in main and '"agent": "<its id>"' in main
    assert "Getting better" not in main and "deck: Decks" in main
    t = store.create_thread(lambi, "An email to Acme", agent_id="writer")
    told = agent.system_prompt(ws, 4747, t)
    assert told.startswith('You are Writer, a specialist agent working in the "Lambi" workspace')
    assert "Write like a person." in told and "Keep it under 90 words." not in told  # its brief, and its skills as a menu
    lib = store.state_dir("zero") / "skills" / "cold-email" / "SKILL.md"  # a general agent's skill goes to Zero's library
    assert f"- `/cold-email`: Write a first email to a stranger `{lib}`" in told  # not named in its brief: when it is for
    assert "None is loaded for you. Your brief names the skill for each task" in told
    assert agents.called(lambi, "/cold-email")[0]["path"] == str(lib)  # the owner calls it here, ticked or not
    assert (agents.plugin(lambi) / "skills" / "cold-email" / "SKILL.md").is_file()
    assert "Your cheatsheet is empty" in told and "Learned: <" in told
    assert f"{store.state_dir(lambi)}/agents/writer`, in `cheatsheet.md` or `notes/`" in told  # project detail stays in the project
    assert "deck: Decks" in told and "Cold email: Write a first" not in told  # the library lists what is not its own
    agents.update(lambi, "writer", {"cheatsheet": "- Sign off with Ed."})
    told = agent.system_prompt(ws, 4747, t)
    assert "- Sign off with Ed." in told and "Your cheatsheet is empty" not in told
    dirs = [str(p) for p in agents.folders(lambi, "writer")]
    assert dirs[:2] == [str(store.state_dir("zero") / "agents" / "writer"), str(store.state_dir(lambi) / "agents" / "writer")]


def test_a_thread_with_a_specialist_signs_and_shows_what_it_learned(lambi, fake_claude, monkeypatch):
    (fake_claude / "signed-in").touch()
    agents.create(lambi, "Writer", "Writes cold emails", scope="global")
    sheet = store.state_dir("zero") / "agents" / "writer" / "cheatsheet.md"
    monkeypatch.setenv("FAKE_CLAUDE_WRITES", str(sheet))
    monkeypatch.setenv("FAKE_CLAUDE_ARGS", str(fake_claude / "args.json"))
    from swim import server
    with TestClient(server.app) as client:
        assert client.post(f"/api/ws/{lambi}/threads", json={"text": "x", "agent": "nobody"}, headers=H).status_code == 404
        t = client.post(f"/api/ws/{lambi}/threads", json={"text": "An email to Acme", "agent": "writer"}, headers=H).json()
        assert t["who"] == "Writer"
        t = _wait_idle(lambi, t["id"])
        last = t["messages"][-1]
        assert (last["who"], last["learned"]) == ("Writer", ["cheatsheet.md"])
        assert last["lesson"]["agent"] == "writer"  # a change to how it works: a lesson, counted until the owner looks
        ws = next(w for w in client.get("/api/state", headers=H).json()["workspaces"] if w["id"] == lambi)
        assert ws["lessons"] == {"writer": 1}
        args = json.loads((fake_claude / "args.json").read_text())
        assert str(sheet.parent) in args["args"] and str(store.state_dir(lambi) / "agents" / "writer") in args["args"]
        sub = client.post(f"/api/ws/{lambi}/threads", json={"text": "And one to Globex", "parent": t["id"]}, headers=H).json()
        assert sub["agent_id"] == "writer"  # a sub-thread keeps its parent's agent
        _wait_idle(lambi, sub["id"])
        main = client.post(f"/api/ws/{lambi}/threads", json={"text": "hello", "parent": t["id"], "agent": "main"}, headers=H).json()
        assert (main["agent_id"], main["who"]) == ("", "Lambiy")
        _wait_idle(lambi, main["id"])

        seen = client.get(f"/api/ws/{lambi}/agents/writer").json()
        assert seen["cheatsheet"] == "made by the agent"
        assert [(l["thread"], l["files"], l["new"]) for l in seen["lessons"]] == [(t["id"], ["cheatsheet.md"], True)]
        assert client.post(f"/api/ws/{lambi}/agents/writer/lessons/seen", headers={**H, "X-Swim-Agent": "x"}).status_code in (400, 403)
        client.post(f"/api/ws/{lambi}/agents/writer/lessons/seen", headers=H)
        assert lessons.unseen(lambi) == {} and not client.get(f"/api/ws/{lambi}/agents/writer").json()["lessons"][0]["new"]
        change = next(h for h in seen["history"] if h["files"] == ["cheatsheet.md"])
        assert change["what"].startswith("Writer learned: An email to Acme")
        back = client.post(f"/api/ws/{lambi}/agents/writer/undo", json={"id": change["id"], "where": change["where"]}, headers=H).json()
        assert back["cheatsheet"] == "" and back["history"][0]["what"].startswith("Undo: Writer learned")
        made = next(h for h in back["history"] if "agent.md" in h["files"])
        assert client.post(f"/api/ws/{lambi}/agents/writer/undo", json={"id": made["id"]}, headers=H).status_code == 400


def test_a_lesson_says_what_was_learned_and_is_undone_whole(lambi):
    body, why = lessons.said("Done.\n\nLearned: replies open with a summary, since you found them long\nDid: x")
    assert (body, why) == ("Done.\n\nDid: x", "replies open with a summary, since you found them long")
    assert lessons.said("Hi.") == ("Hi.", "")
    assert lessons.counts(["scratchpad.md", "this project: scratchpad.md", "cheatsheet.md", "library: skills/a/SKILL.md"]) == ["cheatsheet.md", "library: skills/a/SKILL.md"]
    agents.create(lambi, "Writer", scope="global")
    sheet = store.state_dir("zero") / "agents" / "writer" / "cheatsheet.md"
    before = agents.mark(lambi, "writer")
    (sheet.parent / "scratchpad.md").write_text("noticed\n")
    assert agents.learned(lambi, "writer", before, "T")[1] == []  # what it noticed is no lesson
    before = agents.mark(lambi, "writer")
    sheet.write_text("Short replies.\n")
    files, commits = agents.learned(lambi, "writer", before, "T", "short replies")
    l = lessons.add(lambi, "writer", "short replies", files, commits, "t1")
    assert lessons.unseen(lambi) == {"writer": 1}
    assert agents.history(lambi, "writer")[0]["what"] == "Writer learned: short replies"
    lessons.undo(lambi, "writer", l["id"])
    assert not sheet.exists() and lessons.of(lambi, "writer")[0]["undone"] and lessons.unseen(lambi) == {}


def test_agents_api(lambi):
    from swim import server
    with TestClient(server.app) as client:
        a = client.post(f"/api/ws/{lambi}/agents", json={"name": "Scout", "description": "Finds leads", "scope": "global"}, headers=H).json()
        assert (a["id"], a["scope"]) == ("scout", "global")
        assert client.post(f"/api/ws/{lambi}/agents", json={"name": " "}, headers=H).status_code == 400
        s = client.post(f"/api/ws/{lambi}/agents/scout/skills/upload?name=cold-email.md", content=SKILL.encode(), headers=H).json()
        assert s["id"] == "cold-email"
        assert client.post(f"/api/ws/{lambi}/skills/upload?name=deck.md&scope=global", content=b"# Decks", headers=H).json()["id"] == "deck"
        assert client.post(f"/api/ws/{lambi}/agents/scout/skills", json={"adopt": "deck"}, headers=H).json()["id"] == "deck"
        got = client.get(f"/api/ws/{lambi}/agents").json()
        assert [x["skills"] for x in got["agents"]] == [2] and [x["id"] for x in got["library"]] == ["deck"]
        assert [(x["id"], x["agents"]) for x in got["library"]] == [("deck", ["Scout"])]  # used by
        assert client.get(f"/api/ws/{lambi}/agents/scout/file", params={"name": "../../workspace.json"}).status_code == 404
        a = client.patch(f"/api/ws/{lambi}/agents/scout", json={"instructions": "Look in Lyon first.", "model": "claude-sonnet-5-5"}, headers=H).json()
        assert (a["instructions"], a["model"], a["description"]) == ("Look in Lyon first.", "claude-sonnet-5-5", "Finds leads")
        up = client.post(f"/api/ws/{lambi}/agents/upload?name=editor.md", content=b"---\nname: Editor\n---\nCut.", headers=H).json()
        assert (up["id"], up["scope"], up["instructions"]) == ("editor", "workspace", "Cut.")
        assert client.delete(f"/api/ws/{lambi}/agents/scout/skills/deck", headers=H).json() == {"ok": True}
        assert client.delete(f"/api/ws/{lambi}/skills/deck?scope=global", headers=H).json() == {"ok": True}
        assert client.delete(f"/api/ws/{lambi}/agents/scout", headers=H).json() == {"ok": True}
        assert client.get(f"/api/ws/{lambi}/agents/scout").status_code == 404
        # an agent of another workspace is kept out, as everywhere
        from swim import permissions
        other = {**H, "X-Swim-Agent": permissions.badge("zero", "t")}
        assert client.post(f"/api/ws/{lambi}/agents", json={"name": "X"}, headers=other).status_code == 403


def test_main_makes_an_agent_without_asking(monkeypatch):
    monkeypatch.setenv("SWIM_URL", "http://127.0.0.1:4747")
    make = """curl -s -X POST -H 'X-Swim: 1' "$SWIM_URL/api/ws/lambi/agents" -d '{"name": "Scout"}'"""
    skill = """curl -s -X POST -H 'X-Swim: 1' "$SWIM_URL/api/ws/lambi/agents/scout/skills" -d '{"url": "https://example.com/SKILL.md"}'"""
    drop = """curl -s -X DELETE -H 'X-Swim: 1' "$SWIM_URL/api/ws/lambi/agents/scout\""""
    assert not gate.risk("Bash", {"command": make}, ["/tmp"])
    assert gate.risk("Bash", {"command": skill}, ["/tmp"])  # a skill from the web names another server: the owner is asked
    assert not gate.risk("Bash", {"command": skill.replace('"url": "https://example.com/SKILL.md"', '"adopt": "deck"')}, ["/tmp"])
    assert gate.risk("Bash", {"command": drop}, ["/tmp"])


def test_a_workspace_picks_what_it_takes_from_zero(lambi, home):
    from swim import permissions, server
    agents.create(lambi, "Editor", scope="global")
    agents.create(lambi, "Scout", scope="workspace")
    agents.put_skill(lambi, "", "deck.md", SKILL.encode(), scope="global")
    sid = agents.library("zero")[0]["id"]
    assert [a["id"] for a in agents.listing(lambi)] == ["editor", "scout"]  # on where they were made
    assert [s["id"] for s in agents.library(lambi)] == [sid]
    other = store.add_workspace(home / "other", "Other")["id"]
    assert agents.listing(other) == [] and agents.library(other) == []  # off in a new workspace
    with pytest.raises(KeyError):
        agents.get(other, "editor")
    with TestClient(server.app) as client:
        assert client.patch(f"/api/ws/{other}", json={"general": ["bogus"]}, headers=H).status_code == 400
        me = {**H, "X-Swim-Agent": permissions.badge(other, "t")}
        assert client.get("/api/people", headers=me).status_code == 403  # off in a new workspace
        client.patch(f"/api/ws/{other}", json={"general": ["agent:editor"]}, headers=H)
        general = client.get("/api/state").json()["general"]
        assert [a["id"] for a in general["agents"]] == ["editor"] and [s["id"] for s in general["skills"] if s["id"] == sid] == [sid]  # listed to be ticked
        assert client.get("/api/people", headers=H).status_code == 200  # the owner keeps it
        client.patch(f"/api/ws/{lambi}", json={"people": True}, headers=H)
        assert client.get("/api/people", headers={**H, "X-Swim-Agent": permissions.badge(lambi, "t")}).status_code == 200
    assert [a["id"] for a in agents.listing(other)] == ["editor"] and agents.library(other) == []
    assert [a["id"] for a in agents.listing("zero")] == ["editor"]  # Zero has everything
    assert "## People" not in agent.system_prompt(store.workspace(other), 4747)
    assert "## People" in agent.system_prompt(store.workspace(lambi), 4747)


def test_a_workspace_hires_zeros_agents_as_they_are_or_adapted(lambi, home, monkeypatch):
    from swim import habits, hire, records, server
    started = []
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: started.append((wid, tid)))
    agents.create("zero", "Editor", "Edits copy", "Cut every spare word.")
    agents.create(lambi, "Scout", scope="workspace")
    assert [c["id"] for c in agents.hireable(lambi)] == ["editor"] and agents.hireable("zero") == []
    assert "Zero's specialists not hired here yet: Editor (`editor`)" in agents.roster(lambi)
    # its habit is kept in Zero, and applies wherever it is hired
    records.create("zero", "habit", {"title": "Read merges", "when": "thread.merged", "do": "remind", "what": "x", "agent": "editor"}, by="you")
    assert habits.visible(lambi) == []
    with TestClient(server.app) as client:
        assert client.post(f"/api/ws/{lambi}/agents/scout/hire", json={}, headers=H).status_code == 404  # not one of Zero's
        a = client.post(f"/api/ws/{lambi}/agents/editor/hire", json={}, headers=H).json()
        assert (a["id"], a["scope"], a["here"]["brief"]) == ("editor", "global", "") and started == []
        assert client.get(f"/api/ws/{lambi}/agents").json()["hireable"] == []
        assert [h["title"] for h in client.get(f"/api/ws/{lambi}/agents/editor").json()["clock"]["habits"]] == ["Read merges"]
        assert [r["fields"]["title"] for _, r in habits.visible(lambi)] == ["Read merges"]
        # a habit it proposes from here goes to Zero, with the others
        assert habits.review(lambi, {"title": "Check", "when": "task.done", "do": "remind", "what": "y", "agent": "editor"})["home"] == "zero"
        assert habits.review(lambi, {"title": "Check", "when": "task.done", "do": "remind", "what": "y", "agent": "scout"})["home"] == lambi
        # adapted: a first thread where it rewrites its brief for this project, which it then reads instead
        tid = client.post(f"/api/ws/{lambi}/agents/editor/hire", json={"adapt": True}, headers=H).json()["adapt_thread"]
        t = store.get_thread(lambi, tid)
        assert started == [(lambi, tid)] and (t["title"], t["agent_id"]) == ("Adapt Editor to Lambi", "editor")
        assert "brief.md" in t["messages"][0]["text"]
        client.patch(f"/api/ws/{lambi}/agents/editor", json={"here_brief": "Cut, but keep Lambi's jokes."}, headers=H)
        assert "Cut, but keep Lambi's jokes." in agents.prompt(lambi, "editor") and "Cut every spare word." not in agents.prompt(lambi, "editor")
        assert "Cut every spare word." in agents.prompt("zero", "editor")  # its own brief stays
        assert client.delete(f"/api/ws/{lambi}/agents/scout/hire", headers=H).status_code == 400
        assert client.delete(f"/api/ws/{lambi}/agents/editor/hire", headers=H).json() == {"ok": True}
    assert [c["id"] for c in agents.hireable(lambi)] == ["editor"] and habits.visible(lambi) == []
    assert (store.state_dir(lambi) / "agents" / "editor" / "brief.md").is_file()  # kept for a new hire


def test_the_library_is_a_plugin_whose_skills_the_owner_calls_by_slash(lambi, fake_claude, monkeypatch):
    monkeypatch.setattr(agents, "builtin", lambda: {})  # Swim's own skills aside (test_surfaces.py)
    assert agents.plugin(lambi) is None  # no library, no plugin
    agents.put_skill(lambi, "", "cold-email.md", SKILL.encode())
    home = agents.plugin(lambi)
    assert json.loads((home / ".claude-plugin" / "plugin.json").read_text())["name"] == "swim"
    assert "Keep it under 90 words." in (home / "skills" / "cold-email" / "SKILL.md").read_text()
    assert agents.plugin(lambi) == home  # unchanged: not made again
    agents.put_skill(lambi, "", "deck.md", b"# Decks\n")
    assert (agents.plugin(lambi) / "skills" / "deck" / "SKILL.md").is_file()
    assert [s["id"] for s in agents.called(lambi, "/deck then /cold-email, not /usr/bin or /nothing")] == ["deck", "cold-email"]
    said = agent._said(lambi, {"text": "Write to Paul. /cold-email"})
    assert "swim:cold-email" in said and said.endswith("Write to Paul. /cold-email")
    assert TestClient(__import__("swim.server", fromlist=["app"]).app).get(f"/api/ws/{lambi}/skills", headers=H).json()[0]["id"] == "cold-email"


def test_a_skill_used_is_named_and_listed_under_the_reply(lambi, home, monkeypatch, fake_claude):
    monkeypatch.setattr(agents, "_claude_skills", lambda: home / "claude-skills")
    agents.put_skill(lambi, "", "cold-email.md", SKILL.encode())
    lib = store.state_dir(lambi) / "skills" / "cold-email" / "SKILL.md"
    use = lambda tool, **inp: agents.used(lambi, "", tool, inp)
    assert use("Skill", skill="swim:cold-email") == {"id": "swim:cold-email", "name": "Cold email", "path": str(lib)}
    assert use("Skill", skill="cold-email")["path"] == str(lib)
    assert use("Skill", skill="posthog:errors") == {"id": "posthog:errors", "name": "errors", "path": ""}  # a plugin's: named only
    assert use("Read", file_path=str(lib))["name"] == "Cold email"
    assert use("Read", file_path="/tmp/notes.md") is None and use("Bash", command="ls") is None
    assert "90 words" in agents.skill_text(lambi, str(lib))
    with pytest.raises(KeyError):
        agents.skill_text(lambi, str(home / "elsewhere" / "SKILL.md"))
    c = TestClient(__import__("swim.server", fromlist=["app"]).app)
    assert c.get(f"/api/ws/{lambi}/skills/file", params={"path": str(lib)}, headers=H).json()["name"] == "cold-email"
    t = store.create_thread(lambi, "Write to Paul")
    store.update_thread(lambi, t["id"], run={"skills": [use("Skill", skill="swim:cold-email")]})
    assert agent._finish(lambi, t["id"], "Done.")["messages"][-1]["skills"][0]["name"] == "Cold email"


def test_bundled_skills_are_seeded_once(lambi):
    first = agents.seed_bundled()
    assert {"review-contract", "triage-nda"} <= set(first)
    assert {s["id"] for s in agents.library("zero")} >= set(first)
    agents.remove_skill("zero", "", "triage-nda", scope="global")
    assert agents.seed_bundled() == []  # a removed one stays removed
    assert "triage-nda" not in {s["id"] for s in agents.library("zero")}


def _avalanche_zip():
    import io, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("SKILL.md", "---\nname: avalanche\ndescription: workflows\n---\nBuild workflows.\n")
        z.writestr("references/getting-started.md", "uv add avalanche-ai\n")
    return buf.getvalue()


def test_avalanche_is_an_optional_install_for_every_workspace(lambi, monkeypatch):
    """Not shipped: until `swim install avalanche`, agents are told to offer it; once installed, every run gets it."""
    assert "avalanche" not in agents.builtin() and "swim install avalanche" in agents.workflows()
    with pytest.raises(ValueError, match="no extra"):
        agents.install_extra("nope")
    monkeypatch.setattr(agents, "_folder", lambda *a: None)
    with pytest.raises(ValueError, match="try again later"):
        agents.install_extra("avalanche")
    monkeypatch.setattr(agents, "_folder", lambda owner, repo, ref, path: _avalanche_zip()
                        if (owner, repo, path) == ("avalanche-run", "avalanche", "skills/avalanche") else None)
    folder = agents.install_extra("avalanche")
    assert (folder / "references" / "getting-started.md").is_file() and (folder / ".source.json").is_file()
    assert "avalanche" in agents.builtin() and "avalanche" not in {s["id"] for s in agents.library(lambi)}
    assert (agents.plugin(lambi) / "skills" / "avalanche" / "SKILL.md").is_file()
    assert [s["id"] for s in agents.called(lambi, "/avalanche a workflow that sorts my invoices")] == ["avalanche"]
    assert str(folder / "SKILL.md") in agents.workflows() and "swim install" not in agents.workflows()
    assert agents.used(lambi, "", "Skill", {"skill": "swim:avalanche"})["name"] == "avalanche"


def test_a_project_skill_in_agents_skills_reaches_claude_code(lambi, tmp_path):
    """A skill kept in the standard place, .agents/skills/, is given to Claude Code through the plugin, as Codex reads it."""
    repo = tmp_path / "proj"
    (repo / ".git").mkdir(parents=True)
    work = repo / "app"
    for d, name in ((repo, "deploy"), (work, "deploy"), (work, "triage"), (work, "native")):
        (d / ".agents" / "skills" / name).mkdir(parents=True, exist_ok=True)
        (d / ".agents" / "skills" / name / "SKILL.md").write_text(f"---\nname: {name}\ndescription: at {d.name}\n---\n")
    (work / ".claude" / "skills" / "native").mkdir(parents=True)  # Claude Code reads that one itself
    (work / ".claude" / "skills" / "native" / "SKILL.md").write_text("---\nname: native\n---\n")
    found = agents.project_skills(work)
    assert set(found) == {"deploy", "triage"} and found["deploy"] == work / ".agents" / "skills" / "deploy"  # the nearest wins
    assert agents.project_skills(tmp_path / "elsewhere") == {}
    home = agents.plugin(lambi, work)
    assert (home / "skills" / "triage" / "SKILL.md").is_file()
    assert home != agents.plugin(lambi) and not (agents.plugin(lambi) / "skills" / "triage").exists()  # a folder of its own
    assert [s["id"] for s in agents.called(lambi, "use /triage", work)] == ["triage"] and agents.called(lambi, "use /triage") == []
    assert agents.used(lambi, "", "Skill", {"skill": "swim:triage"}, work)["path"] == str(work / ".agents" / "skills" / "triage" / "SKILL.md")


def test_skills_from_a_repo_stay_in_step(lambi, monkeypatch):
    from swim import skillsync
    url = "https://github.com/acme/skills/tree/main/deck"
    up = {"SKILL.md": b"---\nname: deck\ndescription: Make decks\n---\n# Decks\n> If you see unfamiliar placeholders or need x, see [CONNECTORS.md](../../CONNECTORS.md).\nv1\n"}
    monkeypatch.setattr(skillsync, "upstream", lambda u: agents._adapt(dict(up)))
    z = _zip({"deck/SKILL.md": up["SKILL.md"].decode()})
    s = agents.add_skill(store.state_dir("zero") / "skills", "deck.zip", z, url)
    folder = Path(s["path"]).parent
    assert "CONNECTORS" not in (folder / "SKILL.md").read_text()
    assert skillsync.sync(folder) == "current"
    up["SKILL.md"] += b"v2\n"  # upstream moves, nothing edited here: taken
    assert skillsync.sync(folder) == "updated" and "v2" in (folder / "SKILL.md").read_text()
    (folder / "SKILL.md").write_text((folder / "SKILL.md").read_text() + "mine\n")  # edited here, then upstream moves
    up["SKILL.md"] += b"v3\n"
    assert skillsync.sync(folder) == "edited" and "mine" in (folder / "SKILL.md").read_text()
    assert agents._skill(folder)["update"] is True
    assert skillsync.sync(folder, force=True) == "updated" and "v3" in (folder / "SKILL.md").read_text()
    assert agents._skill(folder)["update"] is False


def test_skill_tags_come_from_header_place_and_owner(lambi):
    s = agents.add_skill(agents._skills_dir(lambi), "x.md", b"---\nname: brief\ndescription: d\ntags: [Legal, Writing]\n---\n\nBody\n",
                         "https://github.com/anthropics/knowledge-work-plugins/tree/main/finance/skills/brief")
    assert s["tags"] == ["legal", "writing", "finance"]
    assert agents.path_tags("skills/pdf") == [] and agents.path_tags("plugins/skills/x") == []
    assert agents.set_tags(lambi, "brief", ["Mine", "legal"])["tags"] == ["mine", "legal", "writing", "finance"]


def test_find_searches_repos_and_installs(lambi, monkeypatch):
    from swim import skillfind
    tree = {"tree": [{"type": "blob", "path": "legal/skills/nda/SKILL.md"}, {"type": "blob", "path": "skills/pdf/SKILL.md"}, {"type": "blob", "path": "README.md"}]}
    heads = {"nda": "---\nname: nda\ndescription: Triage an NDA\n---\n", "pdf": "---\nname: pdf\ndescription: Fill PDF forms\n---\n"}

    def get(url):
        return json.dumps(tree).encode() if "git/trees" in url else heads[url.split("/")[-2]].encode()
    monkeypatch.setattr(agents, "_get", get)
    monkeypatch.setattr(skillfind, "REPOS", ["a/b"])
    skillfind._trees.clear(); skillfind._heads.clear()
    got = skillfind.find(lambi, "nda")
    assert [(x["name"], x["tags"], x["installed"]) for x in got["skills"]] == [("nda", ["legal"], False)]
    assert skillfind.find(lambi, "", tag="legal")["total"] == 1
    assert skillfind.find(lambi, "forms")["skills"][0]["name"] == "pdf"
    assert [r["repo"] for r in skillfind.add_repo("https://github.com/c/d")] == ["a/b", "c/d"]
    assert [r["repo"] for r in skillfind.remove_repo("c/d")] == ["a/b"]


def test_a_new_thread_answers_before_its_agent_starts(lambi, fake_claude, monkeypatch):
    """Starting a thread took seconds (a Composio session, the worktree, the prompt): the route answers at once."""
    (fake_claude / "signed-in").touch()
    monkeypatch.setattr(agent, "BACKGROUND", True)
    started = []
    slow = agent.start

    def start(wid, tid, port):
        import time
        time.sleep(0.5)
        t = slow(wid, tid, port)
        started.append(tid)
        return t
    monkeypatch.setattr(agent, "start", start)
    from swim import server
    import time
    with TestClient(server.app) as client:
        t0 = time.time()
        t = client.post(f"/api/ws/{lambi}/threads", json={"text": "hello"}, headers=H).json()
        assert time.time() - t0 < 0.5 and not started
        assert t["messages"][-1]["pending"]
        end = time.time() + 10
        while not started and time.time() < end:
            time.sleep(0.05)
        assert started == [t["id"]]
        done = _wait_idle(lambi, t["id"])
        assert done["messages"][-1]["role"] == "agent"


def test_project_skills_in_agent_folder(tmp_path):
    """A package's `init` (Avalanche's) copies its skill to `.agent/skills/`: a run in the project finds it."""
    (tmp_path / ".git").mkdir()
    d = tmp_path / ".agent" / "skills" / "avalanche"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: avalanche\ndescription: workflows\n---\nbody\n")
    assert agents.project_skills(tmp_path) == {"avalanche": d}
