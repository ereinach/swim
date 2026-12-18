import shutil

import pytest

from swim import auth, files, store

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    (tmp_path / "me").mkdir()
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    shop = tmp_path / "shop"
    (shop / "src").mkdir(parents=True)
    (shop / "src" / "app.py").write_text("print('hi')\nx = 1\n")
    (shop / ".env").write_text("KEY=1\n")
    store.add_workspace(shop, "Shop", wid="shop")
    return tmp_path


def test_a_path_named_in_a_reply_is_found_with_its_line(home):
    got = files.which("shop", "", ["src/app.py:2", ".env", "src", "nowhere.py", "pulse.changed", "https://x.com/a.py"])
    assert got["src/app.py:2"]["kind"] == "file" and got["src/app.py:2"]["line"] == 2 and got["src/app.py:2"]["shown"] == "src/app.py"
    assert got[".env"]["kind"] == "file"
    assert got["src"]["kind"] == "dir"
    assert got["nowhere.py"] is None and got["pulse.changed"] is None and got["https://x.com/a.py"] is None


def test_a_thread_copy_comes_before_the_folder(home):
    wt = store.state_dir("shop") / "worktrees" / "t1"
    (wt / "src").mkdir(parents=True)
    (wt / "src" / "app.py").write_text("changed in the thread\n")
    assert files.which("shop", "t1", ["src/app.py"])["src/app.py"]["path"] == str((wt / "src" / "app.py").resolve())
    assert files.which("shop", "t1", [".env"])[".env"]["path"] == str((home / "shop" / ".env").resolve())  # not tracked: only in the folder


def test_nothing_outside_the_folder_and_the_home(home, tmp_path):
    (tmp_path / "elsewhere.txt").write_text("no")
    (home / "me" / "notes.md").write_text("mine")
    got = files.which("shop", "", [str(tmp_path / "elsewhere.txt"), "~/notes.md", "../elsewhere.txt"])
    assert got[str(tmp_path / "elsewhere.txt")] is None and got["../elsewhere.txt"] is None
    assert got["~/notes.md"]["shown"] == "~/notes.md"


def test_read_list_and_save_without_losing_a_change_on_disk(home):
    p = str(home / "shop" / "src" / "app.py")
    f = files.read("shop", p)
    assert f["text"].startswith("print") and f["writable"]
    assert [e["name"] for e in files.listing("shop", str(home / "shop"))["entries"]] == [".swim", "src", ".env"]  # folders first
    r = files.write("shop", p, "x = 2\n", f["stamp"])
    assert (home / "shop" / "src" / "app.py").read_text() == "x = 2\n"
    with pytest.raises(ValueError):
        files.write("shop", p, "x = 3\n", f["stamp"])  # the stamp read before is no longer the file's
    files.write("shop", p, "x = 3\n", r["stamp"])
    (home / "shop" / "bin.dat").write_bytes(b"\x00\x01")
    assert files.read("shop", str(home / "shop" / "bin.dat"))["text"] is None


def test_the_routes_are_the_owners(home):
    from fastapi.testclient import TestClient
    from swim import permissions, server
    H = {"X-Swim": "1"}
    with TestClient(server.app) as c:
        t = store.create_thread("shop", "Edit")
        agent = {**H, "X-Swim-Agent": permissions.badge("shop", t["id"])}
        assert c.post("/api/ws/shop/files/which", json={"paths": [".env"]}, headers=agent).status_code == 403
        assert c.post("/api/ws/shop/files/which", json={"paths": [".env"]}, headers=H).json()[".env"]["kind"] == "file"
        p = str(home / "shop" / ".env")
        f = c.get("/api/ws/shop/files/read", params={"path": p}, headers=H).json()
        assert c.put("/api/ws/shop/files/read", json={"path": p, "text": "KEY=2\n", "stamp": f["stamp"]}, headers=H).status_code == 200
        assert c.get("/api/ws/shop/files/read", params={"path": "/nope"}, headers=H).status_code == 404


def test_a_bare_name_is_found_a_few_folders_down_when_it_is_the_only_one(home):
    shop = home / "shop"
    (shop / ".env").unlink()
    (shop / "server").mkdir()
    (shop / "server" / ".env").write_text("KEY=2\n")
    (shop / "node_modules" / "x").mkdir(parents=True)
    (shop / "node_modules" / "x" / ".env").write_text("not this one\n")
    got = files.which("shop", "", [".env", "app.py"])
    assert got[".env"]["path"] == str((shop / "server" / ".env").resolve()) and got[".env"]["shown"] == "server/.env"
    assert got["app.py"]["shown"] == "src/app.py"
    (shop / "web").mkdir()
    (shop / "web" / "app.py").write_text("")
    assert files.which("shop", "", ["app.py"])["app.py"] is None  # two of them: which one is meant is not known


def test_an_env_file_is_the_folders_not_the_threads_copy(home):
    wt = store.state_dir("shop") / "worktrees" / "t1"
    wt.mkdir(parents=True)
    (wt / ".env").write_text("KEY=1\n")
    got = files.which("shop", "t1", [".env"])
    assert got[".env"]["path"] == str((home / "shop" / ".env").resolve())


def _git_shop(home):
    import subprocess
    root = home / "shop"
    (root / ".gitignore").write_text(".env\nlocal.cfg\n")
    (root / "local.cfg").write_text("folder\n")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "First"]):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True, capture_output=True)
    t = store.create_thread("shop", "Edit the app")
    return t, store.thread_dir("shop", t)


def test_a_save_in_a_threads_copy_is_committed_and_told_to_its_agent(home):
    t, wt = _git_shop(home)
    (wt / "notes.txt").write_text("the agent's work in progress\n")
    p = str(wt / "src" / "app.py")
    files.write("shop", p, "x = 3\n", files.read("shop", p)["stamp"])
    work = store.work("shop", store.get_thread("shop", t["id"]))
    assert work["ahead"] == 1  # its Merge button shows
    show = store._hgit(wt, "show", "--name-only", "--format=", "HEAD").stdout.split()
    assert show == ["src/app.py"]  # the owner's file alone: the agent's work stays its own
    t = store.get_thread("shop", t["id"])
    note = files.told(t)
    assert "`src/app.py`" in note and "owner_saved" not in t
    assert files.told(t) == ""


def test_a_file_git_ignores_opens_in_the_folder_not_the_threads_copy(home):
    t, wt = _git_shop(home)
    (wt / "local.cfg").write_text("thread copy\n")
    got = files.which("shop", t["id"], ["local.cfg", "src/app.py"])
    assert got["local.cfg"]["path"] == str((home / "shop" / "local.cfg").resolve())
    assert got["src/app.py"]["path"] == str((wt / "src" / "app.py").resolve())
    assert files.read("shop", str(wt / "local.cfg"))["path"] == str((home / "shop" / "local.cfg").resolve())
