"""Contributions (contribute.py): a thread's change sent to Swim's public repository as a pull request, by the owner
only, and never with a commit the public repository does not have that no thread made."""
import subprocess

import pytest
from fastapi.testclient import TestClient

from swim import agent, contribute, permissions, reports, settings, store
from test_swim import H, home  # noqa: F401  (the fixture)

ID = ["-c", "user.name=T", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false"]


def git(cwd, *args):
    return subprocess.run(["git", *ID, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(cwd, name, text="x\n", msg=None):
    p = cwd / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    git(cwd, "add", "-A")
    git(cwd, "commit", "-q", "-m", msg or f"Add {name}")


@pytest.fixture
def public(home, monkeypatch):  # noqa: F811
    """A 'public' Swim repository and a workspace cloned from it."""
    pub = home / "public"
    pub.mkdir()
    git(pub, "init", "-q", "-b", "main")
    commit(pub, "README.md", "Swim\n")
    monkeypatch.setenv("SWIM_PUBLIC_GIT", str(pub))
    contribute._PUBLIC.clear()
    clone = home / "swim"
    subprocess.run(["git", "clone", "-q", str(pub), str(clone)], check=True, capture_output=True)
    wid = store.add_workspace(clone, "Swim")["id"]
    return pub, clone, wid


def _thread(wid, title="Shortcut", parent=None):
    t = store.create_thread(wid, title, parent=parent)
    return t, store.thread_dir(wid, t)


def _check(wid, t):
    root = store.workspace(wid)["path"]
    from pathlib import Path
    return contribute.check(Path(root), t["branch"], contribute.public_head(Path(root)))


def test_a_clean_clone_may_send_its_threads_work(public):
    pub, clone, wid = public
    t, wt = _thread(wid)
    commit(wt, "swim/web/shortcut.js")
    commit(wt, "tests/test_shortcut.py")
    got = _check(wid, t)
    assert got["commits"] == 2 and got["files"] == ["swim/web/shortcut.js", "tests/test_shortcut.py"]
    # a sub-thread, started from its parent's work not yet merged: both were made on threads
    k, kw = _thread(wid, "Part", parent=t["id"])
    commit(kw, "docs/part.md")
    assert _check(wid, k)["commits"] == 3
    # merged into the folder's branch, the thread's work may still go
    store.merge(wid, t["id"])
    assert _check(wid, t)["commits"] == 2
    # the public main moved on since: still fine
    commit(pub, "CHANGELOG.md")
    contribute._PUBLIC.clear()
    assert _check(wid, t)["commits"] == 2


def test_a_commit_made_outside_a_thread_is_never_pushed(public):
    pub, clone, wid = public
    commit(clone, "notes/plan.md", "private plan\n", "My own change")  # on the folder's main, not public
    t, wt = _thread(wid)
    commit(wt, "swim/x.py")
    with pytest.raises(contribute.Refused, match="commits? the public repository does not have"):
        _check(wid, t)


def test_private_history_merged_into_a_thread_is_refused(public):
    pub, clone, wid = public
    t, wt = _thread(wid)
    commit(wt, "swim/x.py")
    commit(clone, "secret.md", "s\n", "Private")  # the folder moves on, then the thread takes it in
    git(wt, "merge", "-q", "--no-edit", "main")
    with pytest.raises(contribute.Refused, match="made outside a thread"):
        _check(wid, t)


def test_private_folder_and_an_unrelated_history_are_refused(public, home):  # noqa: F811
    pub, clone, wid = public
    t, wt = _thread(wid)
    commit(wt, "private/publish.py")
    with pytest.raises(contribute.Refused, match="private/"):
        _check(wid, t)
    other = home / "private-swim"  # a repository the public one is published from: no history in common
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    commit(other, "README.md", "Swim, private\n")
    owid = store.add_workspace(other, "Mine")["id"]
    o, ow = _thread(owid)
    commit(ow, "swim/y.py")
    with pytest.raises(contribute.Refused, match="does not share its history"):
        _check(owid, o)
    assert contribute.state(owid, o["id"])["ok"] is False


def test_the_block_and_the_prompt(public, home):  # noqa: F811
    pub, clone, wid = public
    body, got = contribute.parse("Done.\n\n```contribute\ntitle: Archive with Cmd+Shift+A\n\nMail me at jane@acme.example.\n```")
    assert body == "Done." and got[0]["title"] == "Archive with Cmd+Shift+A"
    assert "jane@" not in got[0]["body"] and got[0]["taken"] == {"an address": 1}
    assert contribute.parse("Nothing.") == ("Nothing.", None)
    assert contribute.prompt({"path": str(clone)}) == ""  # its origin is a folder
    git(clone, "remote", "set-url", "origin", "git@github.com:someone/swim.git")
    contribute._CLONE.clear()
    assert "contribute block" in contribute.prompt({"path": str(clone)})
    git(clone, "remote", "set-url", "origin", "git@github.com:ereinach/swim-private.git")
    contribute._CLONE.clear()
    assert contribute.prompt({"path": str(clone)}) == ""


def test_only_the_owner_opens_it_and_the_token_stays_out_of_git(public, home, monkeypatch):  # noqa: F811
    pub, clone, wid = public
    fork = home / "fork.git"
    subprocess.run(["git", "init", "-q", "--bare", str(fork)], check=True)
    monkeypatch.setenv("SWIM_FORK_GIT", str(fork))
    calls = []

    def call(method, path, body=None):
        calls.append((method, path, body))
        if path == "/user":
            return {"login": "ada"}
        if path.endswith("/forks"):
            return {"full_name": "ada/swim"}
        if method == "POST" and path.endswith("/pulls"):
            return {"number": 12, "html_url": "https://github.com/ereinach/swim/pull/12"}
        return {}
    monkeypatch.setattr(reports, "_call", call)
    t, wt = _thread(wid)
    commit(wt, "swim/web/shortcut.js")
    t = agent._finish(wid, t["id"], "Done.\n\n```contribute\ntitle: Archive with Cmd+Shift+A\n\nA shortcut.\n```")
    m = next(x for x in t["messages"] if x.get("contribute"))
    assert t["needs_you"]
    from swim.server import app
    with TestClient(app) as c:
        at = f"/api/ws/{wid}/threads/{t['id']}/contribute"
        badge = {**H, "X-Swim-Agent": permissions.badge(wid, t["id"])}
        assert c.post(at, json={"message": m["id"], "do": "open"}, headers=badge).status_code == 403
        assert c.get(at, headers=badge).status_code == 403
        st = c.get(at, headers=H).json()
        assert st["ok"] and st["files"] == ["swim/web/shortcut.js"] and not st["ready"]
        assert c.post(at, json={"message": m["id"], "do": "open"}, headers=H).status_code == 502  # no token yet
        settings.set_key(reports.KEY, "ghp_ownertoken1234567890abcdefghij")
        r = c.post(at, json={"message": m["id"], "do": "open", "fields": {"title": "Archive a thread with Cmd+Shift+A"}}, headers=H)
        assert r.status_code == 200, r.text
        sent = next(x for x in r.json()["messages"] if x["id"] == m["id"])["contribute"][0]
        assert sent["pr"]["number"] == 12 and not r.json()["needs_you"]
        assert c.post(at, json={"message": m["id"], "do": "open"}, headers=H).status_code == 400  # nothing new
        commit(wt, "tests/test_shortcut.py")  # more work after review: the same pull request
        r = c.post(at, json={"message": m["id"], "do": "open"}, headers=H)
        assert r.status_code == 200, r.text
    pushed = git(fork, "rev-parse", f"refs/heads/swim-{t['id']}")
    assert pushed == git(clone, "rev-parse", t["branch"])
    pulls = [x for x in calls if x[1].endswith("/pulls")]
    assert pulls[0][2]["head"] == f"ada:swim-{t['id']}" and pulls[0][2]["base"] == "main"
    assert "read and sent by its owner" in pulls[0][2]["body"]
    assert calls[-1][0] == "PATCH" and calls[-1][1].endswith("/pulls/12")
    leaks = subprocess.run(["grep", "-rl", "ghp_ownertoken", str(clone / ".git"), str(fork)], capture_output=True, text=True).stdout
    assert leaks == ""
    assert reports.KEY not in settings.effective({**store.workspace(wid), "keys": [reports.KEY]})["env"]
