"""Remote mode (remote.py): a request from the network is the owner's only with the token or a listed Tailscale login."""
import json
import os
import shutil

import pytest
from fastapi.testclient import TestClient

from swim import auth, desktop, remote, store

H = {"X-Swim": "1"}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name == "claude" else real(name, *a, **k))
    store.init()
    from swim import server
    monkeypatch.setattr(server, "HOSTS", {*server.HOSTS, "box.tail1.ts.net"})
    return server.app


def test_local_requests_stay_the_owners(app):
    with TestClient(app) as client:
        state = client.get("/api/state").json()
        assert state["host"]["local"] is True
    assert not remote.token(make=False)  # no remote request yet: no token made


def test_a_request_through_a_proxy_is_not_local(app):
    with TestClient(app) as client:  # Tailscale Serve may keep Host 127.0.0.1: the forwarding headers still tell
        assert client.get("/api/state", headers={"X-Forwarded-For": "100.64.0.9"}).status_code == 401
        assert client.get("/", headers={"Host": "box.tail1.ts.net"}).status_code == 401


def test_the_network_needs_the_token(app):
    away = ("100.64.0.9", 4000)
    with TestClient(app, client=away, base_url="http://box.tail1.ts.net") as client:
        assert client.get("/api/state").status_code == 401
        assert client.get("/api/state", headers={"Host": "localhost"}).status_code == 401  # naming it is not being it
        assert client.get("/?token=wrong", follow_redirects=False).status_code == 401
        tok = remote.token()
        assert oct(os.stat(remote._file()).st_mode & 0o777) == "0o600"
        bearer = {"Authorization": f"Bearer {tok}"}
        state = client.get("/api/state", headers=bearer).json()
        assert state["host"]["local"] is False and state["apps"] == []
        assert client.post("/api/ws/zero/open", json={"app": "Finder"}, headers={**H, **bearer}).status_code == 400
        assert client.post("/api/restart", headers=bearer).status_code == 403  # the X-Swim rule stays
        signed = client.get(f"/?token={tok}", follow_redirects=False)
        assert signed.status_code == 303 and signed.headers["location"] == "/"
        assert "httponly" in signed.headers["set-cookie"].lower()
        assert client.get("/api/state").status_code == 200  # the cookie it left
        assert client.get("//evil.example?token=" + tok, follow_redirects=False).headers["location"] == "/"


def test_tailscale_serve_identity(app, monkeypatch):
    monkeypatch.setenv("SWIM_OWNERS", "Owner@example.com")
    served = {"Host": "box.tail1.ts.net", "X-Forwarded-For": "100.64.0.9"}
    with TestClient(app) as client:  # Serve runs on this machine: the request comes from loopback
        assert client.get("/api/state", headers={**served, "Tailscale-User-Login": "owner@example.com"}).status_code == 200
        assert client.get("/api/state", headers={**served, "Tailscale-User-Login": "someone@example.com"}).status_code == 401
    with TestClient(app, client=("100.64.0.9", 4000)) as client:  # straight from the network, the header is not Serve's
        assert client.get("/api/state", headers={**served, "Tailscale-User-Login": "owner@example.com"}).status_code == 401


def test_the_desktop_window_remembers_a_remote_server(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path))
    assert desktop.remote() == {}
    assert desktop.remote("https://box.tail1.ts.net/", "abc") == {"server": "https://box.tail1.ts.net", "token": "abc"}
    assert desktop.remote() == {"server": "https://box.tail1.ts.net", "token": "abc"}
    assert oct(os.stat(tmp_path / "desktop.json").st_mode & 0o777) == "0o600"
    assert desktop.remote("local") == {} and json.loads((tmp_path / "desktop.json").read_text()) == {}


def test_host_of():
    assert remote.host_of({"host": "[::1]:4747"}) == "[::1]"
    assert remote.host_of({"host": "box.ts.net:443"}) == "box.ts.net"
    assert remote.host_of({"host": "localhost"}) == "localhost"


def test_relocate_points_the_old_paths_at_the_new(tmp_path, monkeypatch):
    from swim import relocate
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    store.init()
    config = store.read_json(store.home() / "config.json", {})
    config["workspaces"].append({"id": "lambi", "path": "/Users/me/code/lambi"})
    config["workspaces"].append({"id": "other", "path": "/Users/meta/x"})
    store.write_json(store.home() / "config.json", config)
    projects = tmp_path / "claude"
    (projects / "-Users-me-code-lambi--swim-worktrees-t1").mkdir(parents=True)
    said = relocate.relocate("/Users/me/", "/home/me", projects)
    paths = {w["id"]: w["path"] for w in store.read_json(store.home() / "config.json", {})["workspaces"]}
    assert paths["lambi"] == "/home/me/code/lambi" and paths["other"] == "/Users/meta/x"
    assert paths["zero"] == str(store.home() / "zero")
    assert [d.name for d in projects.iterdir()] == ["-home-me-code-lambi--swim-worktrees-t1"]
    assert said and relocate.relocate("/Users/me", "/home/me", projects) == []  # twice is safe


def test_the_window_opens_at_login_and_stops(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    path = desktop.Path(desktop.autostart(True))
    assert path.exists() and "app" in path.read_text(errors="ignore")
    desktop.autostart(False)
    assert not path.exists()
