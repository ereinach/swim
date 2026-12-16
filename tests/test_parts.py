"""The parts of a workspace switched off (store.PARTS) and the bookmarks of its knowledge base (bookmarks.py)."""
import shutil
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from swim import agent, agents, auth, bookmarks, noctambulist, permissions, quick, store

H = {"X-Swim": "1"}
REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command: it would be a real, billed call
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    (tmp_path / "shop").mkdir()
    store.add_workspace(tmp_path / "shop", "Shop", wid="shop")
    return tmp_path


def test_every_part_is_on_until_switched_off(home):
    assert all(store.part_on("shop", p) for p in store.PARTS)  # a new workspace, or one made before: nothing in `off`
    meta = store.state_dir("shop") / "workspace.json"
    store.write_json(meta, {k: v for k, v in store.read_json(meta).items() if k != "off"})  # as written before parts
    assert all(store.part_on("shop", p) for p in store.PARTS)
    store.update_workspace("shop", {"off": ["agents", "principles"]})
    assert store.part_on("shop", "knowledge") and not store.part_on("shop", "agents") and not store.part_on("shop", "principles")
    with pytest.raises(ValueError):
        store.update_workspace("shop", {"off": ["mail"]})
    with pytest.raises(ValueError):
        store.update_workspace("zero", {"off": ["knowledge"]})  # Zero keeps them all
    assert all(store.part_on("zero", p) for p in store.PARTS)
    store.update_workspace("shop", {"off": []})
    assert all(store.part_on("shop", p) for p in store.PARTS)  # on again: as it was


def test_a_part_switched_off_is_left_out_of_the_prompt(home):
    store.write_doctrine("shop", "# Principles\n\n- Never ship on Fridays.\n")
    store.write_knowledge("shop", "pricing.md", "# Pricing\n")
    agents.create("shop", "Scout", "Finds leads", "Find leads.")
    told = agent.system_prompt(store.workspace("shop"), 4747, {"id": "t1"})
    assert "Never ship on Fridays" in told and "## Knowledge base" in told and "- pricing.md" in told
    assert "`bookmarks/` holds the owner's bookmarks" in told and "under `bookmarks/`" in told
    assert "## Agents" in told and "Scout" in told
    store.update_workspace("shop", {"off": list(store.PARTS)})
    told = agent.system_prompt(store.workspace("shop"), 4747, {"id": "t1"})
    assert "## Principles" not in told and "Never ship on Fridays" not in told
    assert "## Knowledge base" not in told and "pricing.md" not in told and "bookmarks/" not in told
    assert "## Agents" not in told and "Scout" not in told and "/agents\"" not in told
    assert "## History" in told and "## How to reply" in told  # the rest stays
    assert (store.state_dir("shop") / "doctrine.md").exists() and store.read_knowledge("shop", "pricing.md")  # nothing deleted
    assert not quick.find("pricing")  # nor found from the quick bar
    store.update_workspace("shop", {"off": []})
    assert "Never ship on Fridays" in agent.system_prompt(store.workspace("shop"), 4747, {"id": "t1"})


def test_the_switch_goes_through_the_api(home):
    from swim.server import app
    with TestClient(app) as c:
        w = c.patch("/api/ws/shop", json={"off": ["knowledge"]}, headers=H).json()
        assert w["off"] == ["knowledge"]
        assert c.patch("/api/ws/shop", json={"off": ["nope"]}, headers=H).status_code == 400
        shown = next(w for w in c.get("/api/state").json()["workspaces"] if w["id"] == "shop")
        assert shown["off"] == ["knowledge"]  # the page hides its tab (partOn in core.js)
        assert c.post("/api/ws/shop/bookmarks", json={"url": "https://example.com"}, headers=H).status_code == 400


def test_noctambulist_indexes_nothing_where_knowledge_is_off(home, monkeypatch):
    monkeypatch.setattr(agent, "start", lambda wid, tid, port: None)
    store.write_knowledge("shop", "notes.md", "# Notes\n")
    new = {"threads": [], "more": 0, "docs": [], "uploads": []}
    assert "## Index" in noctambulist.brief("shop", new, [], False, "2026-12-09")
    assert "## Index" not in noctambulist.brief("shop", new, [], False, "2026-12-09", index=False)
    store.update_workspace("shop", {"off": ["knowledge"]})
    assert noctambulist.check("shop", 4747) is None  # nothing came in that it would index: no turn
    store.update_workspace("shop", {"off": []})
    tid = noctambulist.check("shop", 4747)  # on again: what came in meanwhile is indexed
    text = store.get_thread("shop", tid)["messages"][-1]["text"]
    assert "## Index" in text and "notes.md" in text


def test_a_bookmark_is_a_pointer_kept_once_per_address(home):
    assert bookmarks.slug("The Pricing Page — Acme!", "https://acme.com/pricing") == "the-pricing-page-acme"
    assert bookmarks.slug("", "https://www.acme.com/pricing/") == "acme-com-pricing"
    name = bookmarks.save("shop", "https://acme.com/pricing", "Acme pricing", "Their tiers")
    assert name == "bookmarks/acme-pricing.md"
    text = store.read_knowledge("shop", name)
    assert text == f"# Acme pricing\n\n[https://acme.com/pricing](https://acme.com/pricing)\n\nSaved {date.today().isoformat()} by the owner.\n\nTheir tiers\n"
    # the same address again: the one file brought up to date, its note kept
    assert bookmarks.save("shop", "https://acme.com/pricing/", "Acme: pricing", by="Shoppy") == name
    got = bookmarks.read(store.read_knowledge("shop", name))
    assert (got["title"], got["url"], got["by"], got["note"]) == ("Acme: pricing", "https://acme.com/pricing/", "Shoppy", "Their tiers")
    assert bookmarks.read("# Old\n\n<https://old.example>\n")["url"] == "https://old.example"  # written by hand, also read
    # another address with the same title: a file of its own
    assert bookmarks.save("shop", "https://acme.com/pricing-old", "Acme pricing") == "bookmarks/acme-pricing-2.md"
    assert [b["name"] for b in bookmarks.all("shop")] == ["bookmarks/acme-pricing-2.md", "bookmarks/acme-pricing.md"]
    for bad in ("", "not an address", "javascript:alert(1)"):
        with pytest.raises(ValueError):
            bookmarks.save("shop", bad)


def test_the_bookmark_route_is_the_owners(home):
    from swim.server import app
    t = store.create_thread("shop", "Look at a site")
    me = {**H, "X-Swim-Agent": permissions.badge("shop", t["id"])}
    with TestClient(app) as c:
        assert c.post("/api/ws/shop/bookmarks", json={"url": "https://example.com", "title": "Example"}, headers=me).status_code == 403
        r = c.post("/api/ws/shop/bookmarks", json={"url": "https://example.com", "title": "Example"}, headers=H)
        assert r.json() == {"name": "bookmarks/example.md"}
        assert c.post("/api/ws/shop/bookmarks", json={"url": "https://example.com"}, headers=H).json() == {"name": "bookmarks/example.md"}
        assert [b["url"] for b in c.get("/api/ws/shop/bookmarks").json()] == ["https://example.com"]
        assert c.get("/api/ws/shop/knowledge/bookmarks/example.md").json()["text"].startswith("# Example\n")
        assert c.post("/api/ws/shop/bookmarks", json={"url": "https://example.com"}).status_code == 403  # no header: refused like every write


def test_a_tab_bookmarks_a_file_as_a_pointer_and_indexes_it(home, tmp_path):
    from swim.server import app
    sd = store.state_dir("shop")
    store.write_knowledge("shop", "research/prices.md", "# Prices\n")
    up = store.save_upload("shop", "deck.pdf", b"%PDF-1")
    folder = Path(store.workspace("shop")["path"]).resolve()
    assert bookmarks.pointer("shop", sd / "knowledge" / "research" / "prices.md") == "swim:doc/shop/research/prices.md"
    assert bookmarks.pointer("shop", store.upload_path("shop", up["id"])) == f"swim:doc/shop/uploads/{up['id']}"
    assert bookmarks.pointer("shop", sd / "worktrees" / "t1" / "out" / "a.csv") == str(folder / "out" / "a.csv")
    (folder / "My notes.txt").write_text("hi")
    with TestClient(app) as c:
        r = c.post("/api/ws/shop/bookmarks", json={"file": str(sd / "knowledge" / "research" / "prices.md")}, headers=H)
        assert r.json() == {"name": "bookmarks/prices-md.md"}
        r = c.post("/api/ws/shop/bookmarks", json={"file": str(folder / "My notes.txt")}, headers=H)
        assert r.json() == {"name": "bookmarks/my-notes-txt.md"}
        assert c.post("/api/ws/shop/bookmarks", json={"file": "/nowhere/at/all"}, headers=H).status_code == 404
        # the browser's page where the owner navigated: its own bookmark, saved again in its one file and its one line
        c.post("/api/ws/shop/bookmarks", json={"url": "https://acme.com/a", "title": "A"}, headers=H)
        c.post("/api/ws/shop/bookmarks", json={"url": "https://acme.com/b", "title": "B"}, headers=H)
        c.post("/api/ws/shop/bookmarks", json={"url": "https://acme.com/a/", "title": "A again"}, headers=H)
        got = {b["name"]: b for b in c.get("/api/ws/shop/bookmarks").json()}
    assert got["bookmarks/prices-md.md"]["url"] == "swim:doc/shop/research/prices.md"
    assert got["bookmarks/prices-md.md"]["path"] == str(sd / "knowledge" / "research" / "prices.md")
    notes = got["bookmarks/my-notes-txt.md"]
    assert notes["url"] == notes["path"] == str(folder / "My notes.txt")  # a path with a space, read back whole
    assert f"(<{folder / 'My notes.txt'}>)" in store.read_knowledge("shop", "bookmarks/my-notes-txt.md")
    assert got["bookmarks/b.md"]["path"] == "" and got["bookmarks/a.md"]["title"] == "A again"
    index = store.read_knowledge("shop", "index/bookmarks.md")
    lines = [l for l in index.splitlines() if l.startswith("- ")]
    assert index.startswith("# Bookmarks\n") and len(lines) == 4
    assert lines[0].endswith("· bookmark · the owner · A again → [bookmarks/a.md](swim:doc/shop/bookmarks/a.md) · [https://acme.com/a/](https://acme.com/a/)")
    assert "[prices.md](swim:doc/shop/research/prices.md)" in lines[-1]


def test_knowledge_shows_sheets_and_pages(home):
    """A spreadsheet in the knowledge base is read as rows; a page and a PDF are served as the projector serves them."""
    import zipfile
    from swim.server import app
    kb = store.state_dir("shop") / "knowledge"
    kb.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(kb / "plan.odt", "w") as z:
        z.writestr("content.xml", '<d xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><text:p>Hello</text:p></d>')
    (kb / "contract.html").write_text("<p>Signed</p>")
    (kb / "deck.pdf").write_bytes(b"%PDF-1.4")
    with TestClient(app) as c:
        assert c.get("/api/ws/shop/knowledge/plan.odt?raw=1&view=1").json() == {"paragraphs": ["Hello"]}
        assert c.get("/api/ws/shop/knowledge/contract.html?view=1").status_code == 400
        page = c.get("/api/ws/shop/knowledge/contract.html?raw=1")
        assert "allow-scripts" in page.headers["content-security-policy"] and page.text == "<p>Signed</p>"
        assert "content-security-policy" not in c.get("/api/ws/shop/knowledge/deck.pdf?raw=1").headers
