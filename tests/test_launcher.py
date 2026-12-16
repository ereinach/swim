"""desktop.install: Swim.app, the desktop window as an app of its own, which a double click updates and opens."""
import json
import plistlib
import shutil
import subprocess
import sys

import pytest

from swim import desktop


@pytest.mark.skipif(not shutil.which("node"), reason="Node is not installed")
def test_the_start_prepares_then_loads_this_checkouts_window(tmp_path):
    start = desktop._start(["/opt/uv", "run", "swim", "app", "--prepare"])
    (tmp_path / "index.js").write_text(start)
    assert subprocess.run(["node", "--check", str(tmp_path / "index.js")]).returncode == 0
    assert '"/opt/uv", ["run", "swim", "app", "--prepare"]' in start
    assert f"cwd: {json.dumps(str(desktop.SHELL.parent))}" in start and json.dumps(str(desktop.SHELL / "main.js")) in start


def test_prepare_says_which_swim_to_show(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(desktop, "update", lambda: "Already up to date.")
    monkeypatch.setattr(desktop, "remote", lambda: {"server": "https://box", "token": "t"})
    assert desktop.prepare(4747) == {"port": 4747, "server": "https://box", "token": "t"}
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["server"] == "https://box"
    monkeypatch.setattr(desktop, "remote", lambda: {})
    monkeypatch.setattr(desktop, "listening", lambda port: True)
    assert desktop.prepare(4747) == {"port": 4747}  # a server already there: nothing started


@pytest.mark.skipif(sys.platform != "darwin" or desktop._electron_app() is None, reason="Swim.app is a Mac's, made from Electron")
def test_swim_app_is_electron_named_swim(tmp_path):
    app = tmp_path / "Swim.app"
    assert desktop.install(app) == str(app)
    with open(app / "Contents" / "Info.plist", "rb") as f:
        info = plistlib.load(f)
    assert info["CFBundleName"] == "Swim" and info["CFBundleIdentifier"] == "app.swim.desktop" and "LSUIElement" not in info
    assert (app / "Contents" / "MacOS" / info["CFBundleExecutable"]).exists()
    assert json.loads((app / "Contents" / "Resources" / "app" / "package.json").read_text())["productName"] == "Swim"
    if info.get("CFBundleIconFile") == "Swim":
        assert (app / "Contents" / "Resources" / "Swim.icns").stat().st_size > 0
    desktop.install(app)  # made again in place
    assert (app / "Contents" / "Resources" / "app" / "index.js").exists()
