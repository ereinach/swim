"""The history of the knowledge base and the principles: each change kept with its thread, seen and undone."""
import subprocess

import pytest
from fastapi.testclient import TestClient

from swim import auth, kbhistory, permissions, store
from swim.server import app


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    store.init()
    (tmp_path / "shop").mkdir()
    store.add_workspace(tmp_path / "shop", "Shop", wid="shop")
    return tmp_path


def test_a_workspace_with_no_knowledge_yet_keeps_its_principles(home):
    clean = lambda: subprocess.run(["git", "status", "--porcelain"], cwd=store.state_dir("shop"), capture_output=True, text=True).stdout
    assert clean() == ""  # the first principles were committed with the workspace
    (store.state_dir("shop") / "doctrine.md").write_text("- Keep it simple.\n", encoding="utf-8")
    assert kbhistory.stamp("shop", "t1") == ["doctrine.md"]
    assert clean() == "" and kbhistory.history("shop", "principles")[0]["what"] == "Principles updated"


def _kb(name, text):
    """An agent editing a file of the knowledge base in place, as it does with its own tools."""
    p = store.state_dir("shop") / "knowledge" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_a_turns_edits_are_kept_as_its_threads_and_never_swept_into_another_commit(home):
    store.write_knowledge("shop", "pricing.md", "# Pricing\n\nFree.\n")
    t = store.create_thread("shop", "Raise the price")
    _kb("pricing.md", "# Pricing\n\n10 a month.\n")
    store.add_message("shop", t["id"], "You", "user", "and the yearly plan?")  # a sweep of the state: the edit stays out of it
    assert not kbhistory.history("shop", "knowledge/pricing.md")[0]["thread"]
    assert kbhistory.stamp("shop", t["id"]) == ["knowledge/pricing.md"]
    assert kbhistory.stamp("shop", t["id"]) == []  # nothing changed, nothing committed
    last, first = kbhistory.history("shop", "knowledge/pricing.md")
    assert (last["thread"], last["title"], last["files"]) == (t["id"], "Raise the price", ["pricing.md"])
    assert first["thread"] == "" and first["what"] == "Knowledge: pricing.md"
    assert "+10 a month." in kbhistory.change("shop", "knowledge/pricing.md", last["sha"])["diff"]


def test_undo_takes_back_one_change_and_brings_back_a_file_removed(home):
    store.write_knowledge("shop", "pricing.md", "Free.\n")
    store.write_knowledge("shop", "rivals.md", "Acme.\n")
    store.write_knowledge("shop", "pricing.md", "Free.\n\nPaid later.\n")
    bad = kbhistory.history("shop", "knowledge/pricing.md")[0]
    kbhistory.undo("shop", "knowledge/pricing.md", bad["sha"])
    assert store.read_knowledge("shop", "pricing.md") == "Free.\n"
    assert store.read_knowledge("shop", "rivals.md") == "Acme.\n"
    assert kbhistory.history("shop", "knowledge/pricing.md")[0]["what"] == "Undo: Knowledge: pricing.md"
    store.delete_knowledge("shop", "rivals.md")
    gone = kbhistory.history("shop", "knowledge")[0]
    assert gone["what"] == "Knowledge: remove rivals.md"
    kbhistory.undo("shop", "knowledge", gone["sha"])
    assert store.read_knowledge("shop", "rivals.md") == "Acme.\n"
    clean = subprocess.run(["git", "status", "--porcelain", "--", "knowledge"], cwd=store.state_dir("shop"), capture_output=True, text=True)
    assert clean.stdout == ""


def test_the_principles_have_a_history_and_only_the_owner_undoes(home):
    c = TestClient(app, headers={"X-Swim": "1"})
    t = store.create_thread("shop", "Tone")
    badge = {"X-Swim-Agent": permissions.badge("shop", t["id"])}
    assert c.put("/api/ws/shop/doctrine", json={"text": "- Be kind.\n"}).status_code == 200
    assert c.put("/api/ws/shop/doctrine", json={"text": "- Be kind.\n- Be loud.\n"}, headers=badge).status_code == 200
    got = c.get("/api/ws/shop/kb-history", params={"of": "principles"}).json()["changes"]
    assert [x["thread"] for x in got[:2]] == [t["id"], ""]
    assert "+- Be loud." in c.get("/api/ws/shop/kb-history", params={"of": "principles", "sha": got[0]["sha"]}).json()["diff"]
    body = {"of": "principles", "sha": got[0]["sha"]}
    assert c.post("/api/ws/shop/kb-history/undo", json=body, headers=badge).status_code == 403
    assert c.post("/api/ws/shop/kb-history/undo", json=body).status_code == 200
    assert store.read_doctrine("shop") == "- Be kind.\n"
    assert c.get("/api/ws/shop/kb-history", params={"of": "../secrets.json"}).status_code == 400
