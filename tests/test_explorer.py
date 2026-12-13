"""The explorer's source on the server (explorer.py): a folder listed with sizes, a file peeked at, an image given, the owner's only."""
import shutil

import pytest
from fastapi.testclient import TestClient

from swim import auth, explorer, permissions, store

REAL_WHICH = shutil.which
H = {"X-Swim": "1"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    (tmp_path / "me" / "code").mkdir(parents=True)
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    box = tmp_path / "me" / "box"
    (box / "Photos").mkdir(parents=True)
    (box / ".git").mkdir()
    (box / "notes.md").write_text("# Notes\n" + "".join(f"line {i}\n" for i in range(100)))
    (box / "Photos" / "a.png").write_bytes(PNG)
    (box / "blob.bin").write_bytes(b"\x00\x01\x02")
    return tmp_path


def test_a_folder_lists_folders_first_with_sizes_and_places(home):
    d = explorer.listing(str(home / "me" / "box"))
    assert [e["name"] for e in d["entries"]] == ["Photos", "blob.bin", "notes.md"]  # hidden left out, folders first
    assert d["entries"][0]["size"] is None and d["entries"][1]["size"] == 3
    assert [p["name"] for p in d["places"]] == ["Home", "code"] and d["places"][0]["path"] == str(home / "me")
    assert ".git" in [e["name"] for e in explorer.listing(str(home / "me" / "box"), hidden=True)["entries"]]
    assert explorer.listing("~/box")["path"] == str((home / "me" / "box").resolve())
    with pytest.raises(ValueError):
        explorer.listing(str(home / "me" / "box" / "notes.md"))


def test_a_peek_gives_a_text_files_first_lines_an_image_and_a_folders_count(home):
    box = home / "me" / "box"
    t = explorer.peek(str(box / "notes.md"))
    assert t["kind"] == "text" and t["text"].startswith("# Notes") and len(t["text"].splitlines()) == explorer.PEEK_LINES
    assert explorer.peek(str(box / "blob.bin"))["kind"] == "other" and "text" not in explorer.peek(str(box / "blob.bin"))
    assert explorer.peek(str(box / "Photos" / "a.png"))["kind"] == "image"
    assert explorer.peek(str(box))["count"] == 3
    with pytest.raises(KeyError):
        explorer.peek(str(box / "gone"))


def test_a_cut_character_at_the_end_still_reads_as_text(home, monkeypatch):
    p = home / "me" / "box" / "accents.txt"
    p.write_text("é" * 20)
    monkeypatch.setattr(explorer, "PEEK_BYTES", 9)  # cuts the fifth é in two
    assert explorer.peek(str(p))["text"] == "éééé"


def test_only_an_image_is_given_whole(home):
    box = home / "me" / "box"
    assert explorer.image(str(box / "Photos" / "a.png"))[1] == "image/png"
    with pytest.raises(ValueError):
        explorer.image(str(box / "notes.md"))


def test_the_routes_are_the_owners(home):
    from swim import server
    store.add_workspace(home / "me" / "box", "Box", wid="box")
    box = home / "me" / "box"
    with TestClient(server.app) as c:
        agent = {**H, "X-Swim-Agent": permissions.badge("box", store.create_thread("box", "Look")["id"])}
        for url in ("/api/folders", "/api/folders/peek?path=" + str(box / "notes.md"), "/api/folders/image?path=" + str(box / "Photos" / "a.png")):
            assert c.get(url, headers=agent).status_code == 403
        assert "Photos" in c.get("/api/folders", params={"path": str(box)}, headers=H).json()["folders"]
        r = c.get("/api/folders/image", params={"path": str(box / "Photos" / "a.png")}, headers=H)
        assert r.status_code == 200 and r.content == PNG and "sandbox" in r.headers["content-security-policy"]
        assert c.get("/api/folders/image", params={"path": str(box / "notes.md")}, headers=H).status_code == 400
        assert c.get("/api/folders/peek", params={"path": str(box / "gone")}, headers=H).status_code == 404
        made = c.post("/api/folders", json={"path": str(box), "name": "New"}, headers=H).json()["path"]
        assert (box / "New").is_dir() and made == str((box / "New").resolve())
        assert c.post("/api/folders", json={"path": str(box), "name": "a/b"}, headers=H).status_code == 400
