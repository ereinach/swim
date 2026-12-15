"""desktop.install: Swim.app, the launcher a double click updates and opens Swim with."""
import plistlib
import subprocess
import sys

import pytest

from swim import desktop


@pytest.mark.skipif(sys.platform != "darwin", reason="Swim.app is a Mac's")
def test_the_launcher_runs_this_checkout_and_ends(tmp_path):
    app = tmp_path / "Swim.app"
    assert desktop.install(app) == str(app)
    script = (app / "Contents" / "MacOS" / "swim").read_text()
    assert f"cd '{desktop.SHELL.parent}'" in script and "'app' '--update'" in script and script.rstrip().endswith("&")
    assert subprocess.run(["sh", "-n", str(app / "Contents" / "MacOS" / "swim")]).returncode == 0
    with open(app / "Contents" / "Info.plist", "rb") as f:
        info = plistlib.load(f)
    assert info["CFBundleExecutable"] == "swim" and info["CFBundleName"] == "Swim" and info["LSUIElement"] is True
    if info.get("CFBundleIconFile"):
        assert (app / "Contents" / "Resources" / "Swim.icns").stat().st_size > 0
    desktop.install(app)  # made again in place
    assert (app / "Contents" / "MacOS" / "swim").exists()
