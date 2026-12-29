"""The build machine (buildhost.py): what is allowed without asking, the gate's refusals, and a real copy and run
against a throwaway sshd on this machine, where there is one."""
import base64
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from swim import buildhost, gate
from test_swim import home  # noqa: F401  (fixture)

SSHD = shutil.which("sshd") or ("/usr/sbin/sshd" if Path("/usr/sbin/sshd").exists() else None)


def test_allowed_is_one_command_that_starts_with_an_allowed_line():
    cfg = {"allow": ["cargo build", "open "]}
    assert buildhost.allowed(cfg, "cargo build") and buildhost.allowed(cfg, "cargo build --release")
    assert buildhost.allowed(cfg, "open target/App.app")
    assert not buildhost.allowed(cfg, "cargo builder") and not buildhost.allowed(cfg, "cargo test")
    for chained in ("cargo build; rm -rf ~", "cargo build && curl x", "cargo build | sh", "cargo build > /etc/x", "cargo build $(id)", "cargo build `id`"):
        assert not buildhost.allowed(cfg, chained), chained


def test_clean_refuses_odd_hosts():
    assert buildhost.clean({"host": "my-mac", "user": "me", "allow": "cargo build\n\n open \n"}) == {"host": "my-mac", "user": "me", "allow": ["cargo build", "open"]}
    with pytest.raises(ValueError):
        buildhost.clean({"host": "-oProxyCommand=x", "user": "me"})
    with pytest.raises(ValueError):
        buildhost.clean({"host": "mac", "user": "me x"})


def test_an_agent_reaching_the_machine_itself_is_asked():
    assert gate.risk("Bash", {"command": "ssh -i ~/.swim/buildhost_ed25519 me@mac id"}, [])
    assert not gate.risk("Bash", {"command": "ls"}, [])


def _gate(tmp_path, command):
    script = tmp_path / "gate.sh"
    script.write_text(buildhost.GATE)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return subprocess.run(["sh", str(script)], env={**os.environ, "HOME": str(home), "SSH_ORIGINAL_COMMAND": command, "SHELL": "/bin/sh"},
                          capture_output=True, text=True), home


def test_the_gate_runs_in_a_threads_folder_and_refuses_the_rest(tmp_path):
    r, home = _gate(tmp_path, "swim-ping")
    assert r.stdout.startswith("ok ")
    (home / "swim-builds" / "ws" / "t1").mkdir(parents=True)
    line = base64.b64encode(b"pwd; echo done").decode()
    r, _ = _gate(tmp_path, f"swim-run ws/t1 {line}")
    assert r.returncode == 0 and r.stdout.strip().endswith("swim-builds/ws/t1\ndone")
    for bad in ("id", "sh -c id", f"swim-run ../.. {line}", f"swim-run /etc {line}", f"swim-run nope {line}",
                "rsync --server -logDtprze.iLsfxC . /etc/", "rsync --server -e.x . swim-builds/../x", "rsync --server . swim-builds/a;id",
                "rsync --server --sender -e.x . .ssh/"):
        r, _ = _gate(tmp_path, bad)
        assert r.returncode != 0 and "refused" in r.stderr, bad
    assert "swim-ping" in (home / ".swim-build" / "log").read_text()


@pytest.mark.skipif(not SSHD or not shutil.which("rsync"), reason="needs sshd and rsync")
def test_copy_and_run_for_real(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "swimhome"))
    home = tmp_path / "mac"
    (home / ".swim-build").mkdir(parents=True)
    (home / ".swim-build" / "gate.sh").write_text(buildhost.GATE)
    (home / ".swim-build" / "gate.sh").chmod(0o700)
    public = buildhost.key().with_suffix(".pub").read_text().strip()
    keys = tmp_path / "authorized_keys"
    keys.write_text(f'command="HOME={home} {home}/.swim-build/gate.sh",restrict {public}\n')
    keys.chmod(0o600)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / "hostkey")], check=True)
    conf = tmp_path / "sshd_config"
    conf.write_text(f"Port 22522\nListenAddress 127.0.0.1\nHostKey {tmp_path}/hostkey\nAuthorizedKeysFile {keys}\n"
                    f"PidFile {tmp_path}/pid\nStrictModes no\nUsePAM no\nPasswordAuthentication no\n")
    daemon = subprocess.Popen([SSHD, "-D", "-e", "-f", str(conf)], stderr=subprocess.PIPE)
    try:
        time.sleep(0.8)
        monkeypatch.setattr(buildhost, "SSH", [*buildhost.SSH, "-p", "22522", "-o", f"UserKnownHostsFile={tmp_path}/known"])
        cfg = {"host": "127.0.0.1", "user": os.environ.get("USER") or "root", "allow": ["cat"]}
        assert buildhost.check({"buildhost": cfg})["ok"]
        src = tmp_path / "src"
        (src / "node_modules").mkdir(parents=True)
        (src / ".gitignore").write_text("node_modules/\n")
        (src / "a.txt").write_text("hello from the thread")
        (src / "node_modules" / "big.js").write_text("x")
        buildhost.copy(cfg, src, "ws/t1")
        there = home / "swim-builds" / "ws" / "t1"
        assert (there / "a.txt").read_text() == "hello from the thread" and not (there / "node_modules").exists()
        (there / "target").mkdir()  # a build cache made there stays through the next copy
        (src / ".gitignore").write_text("node_modules/\ntarget/\n")
        buildhost.copy(cfg, src, "ws/t1")
        assert (there / "target").is_dir()
        r = buildhost._ssh(cfg, "swim-run ws/t1 " + base64.b64encode(b"cat a.txt").decode(), 20)
        assert r.stdout == "hello from the thread"
        assert buildhost._ssh(cfg, "id", 20).returncode != 0  # the key gets no shell
    finally:
        daemon.terminate()


def test_the_line_to_paste_installs_the_gate_and_bounds_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "swimhome"))
    home = tmp_path / "mac"
    (home / ".ssh").mkdir(parents=True)
    (home / ".ssh" / "authorized_keys").write_text("ssh-ed25519 AAAA mine\nssh-ed25519 OLD swim-build\n")
    for _ in range(2):  # pasted twice: still one line for Swim
        r = subprocess.run(["sh", "-c", buildhost.install()], env={**os.environ, "HOME": str(home)}, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    lines = (home / ".ssh" / "authorized_keys").read_text().splitlines()
    assert lines[0] == "ssh-ed25519 AAAA mine" and len(lines) == 2
    assert lines[1].startswith(f'command="{home}/.swim-build/gate.sh",restrict ssh-ed25519 ') and lines[1].endswith(" swim-build")
    assert (home / ".swim-build" / "gate.sh").read_text() == buildhost.GATE


def test_routes_are_the_owners_and_an_unset_machine_says_so(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from swim import auth, store
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    store.init()
    from swim import server
    with TestClient(server.app) as c:
        h = {"X-Swim": "1"}
        assert c.get("/api/ws/zero/buildhost", headers={"X-Swim-Agent": "nobody"}).status_code == 403
        got = c.get("/api/ws/zero/buildhost").json()
        assert got["host"] == "" and got["install"].endswith("| base64 --decode | sh")
        assert c.put("/api/ws/zero/buildhost", headers=h, json={"host": "my-mac", "user": "me", "allow": "cargo build"}).json()["allow"] == ["cargo build"]
        assert "my-mac" in buildhost.prompt("zero")
        assert c.put("/api/ws/zero/buildhost", headers=h, json={"host": "", "user": ""}).json()["host"] == ""
        assert buildhost.prompt("zero") == ""
        tid = store.create_thread("zero", "x")["id"]  # not posted: the route would start a real agent, left running after the test
        assert c.post("/api/ws/zero/build", headers=h, json={"command": "cargo build", "thread": tid}).status_code == 503


def test_a_command_off_the_list_is_put_to_the_owner(home, monkeypatch):  # noqa: F811
    from swim import permissions, store
    store.update_workspace("zero", {"buildhost": {"host": "mac", "user": "me", "allow": ["cargo build"]}})
    t = store.create_thread("zero", "build it")
    real = permissions.owner_says
    monkeypatch.setattr(permissions, "owner_says", lambda *a, **k: real(*a, **{**k, "patience": 0}))
    ran = []
    monkeypatch.setattr(buildhost, "copy", lambda *a: ran.append("copy"))
    monkeypatch.setattr(buildhost, "_ssh", lambda cfg, remote, timeout: ran.append(remote) or subprocess.CompletedProcess([], 0, "ok", ""))
    got = buildhost.run("zero", t["id"], "cargo fmt --all --check")
    assert got["refused"] and "not answered yet" in got["error"] and not ran  # it waits for the owner, never "bad tool name"
    asked = permissions.pending(store.get_thread("zero", t["id"]))
    assert len(asked) == 1 and asked[0]["what"].startswith("cargo fmt --all --check") and asked[0]["risk"]
    store.update_thread("zero", t["id"], go=True, approvals=[])  # a turn sent with !!go: it goes through
    assert buildhost.run("zero", t["id"], "cargo fmt --all --check")["ok"] and ran[0] == "copy"


def test_the_gate_lists_and_drops_a_threads_folder_with_its_derived_data(tmp_path):
    r, home = _gate(tmp_path, "swim-ping")
    assert "gate 2" in r.stdout
    for t in ("t1", "t10"):
        (home / "swim-builds" / "ws" / t / "target").mkdir(parents=True)
        (home / "swim-builds" / "ws" / t / "target" / "big").write_bytes(b"x" * 50_000)
    dd = home / "Library" / "Developer" / "Xcode" / "DerivedData"
    for name, t in (("App-aaa", "t1"), ("App-bbb", "t10")):
        (dd / name).mkdir(parents=True)
        (dd / name / "info.plist").write_text(f"<plist><string>{home}/swim-builds/ws/{t}/App.xcodeproj</string></plist>")
    r, _ = _gate(tmp_path, "swim-list ws")
    assert r.returncode == 0 and sorted(line.split()[0] for line in r.stdout.splitlines()) == ["t1", "t10"]
    r, _ = _gate(tmp_path, "swim-drop ws/t1")
    assert r.returncode == 0 and int(r.stdout.split()[1]) > 0
    assert not (home / "swim-builds" / "ws" / "t1").exists() and not (dd / "App-aaa").exists()
    assert (home / "swim-builds" / "ws" / "t10").exists() and (dd / "App-bbb").exists()
    assert _gate(tmp_path, "swim-drop ws/t1")[0].stdout.strip() == "dropped 0"
    for bad in ("swim-drop ws", "swim-drop ws/../..", "swim-drop /etc/x", "swim-drop ws/t10/target", "swim-drop ../x",
                "swim-drop ws//t10", "swim-list ..", "swim-list a/b", "swim-drop ws/*"):
        r, _ = _gate(tmp_path, bad)
        assert r.returncode != 0 and "refused" in r.stderr, bad
    assert (home / "swim-builds" / "ws" / "t10").exists()


def test_the_sweep_drops_archived_gone_and_idle_folders(home, monkeypatch):  # noqa: F811
    from datetime import datetime, timedelta
    from swim import store
    store.update_workspace("zero", {"buildhost": {"host": "mac", "user": "me", "allow": []}})
    live, old, done = (store.create_thread("zero", w) for w in ("live", "old", "done"))
    store.update_thread("zero", done["id"], archived=True)
    later = datetime.now().astimezone() + timedelta(days=buildhost.IDLE_DAYS + 1)
    store.write_json(buildhost._ledger("zero"), {live["id"]: later.isoformat(), old["id"]: "2026-01-01T00:00:00+00:00"})
    calls = []

    def ssh(cfg, remote, timeout):
        calls.append(remote)
        if remote.startswith("swim-list"):
            return subprocess.CompletedProcess([], 0, "".join(f"{t} 100\n" for t in (live["id"], old["id"], done["id"], "nothread")), "")
        return subprocess.CompletedProcess([], 0, "dropped 100\n", "")

    monkeypatch.setattr(buildhost, "_ssh", ssh)
    got = buildhost.sweep("zero", now=later)
    assert {d["thread"]: d["why"] for d in got["dropped"]} == {old["id"]: "idle", done["id"]: "archived", "nothread": "gone"}
    assert got["kept"] == 1 and got["freed"] == 300 and calls[0] == "swim-list zero"
    assert done["id"] not in store.read_json(buildhost._ledger("zero"))
    monkeypatch.setattr(buildhost, "_ssh", lambda *a: subprocess.CompletedProcess([], 1, "", "Swim's gate refused: only Swim's copies and runs"))
    assert buildhost.sweep("zero")["old"]
