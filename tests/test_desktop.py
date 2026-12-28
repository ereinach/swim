"""The desktop app's own tests, written for Node's test runner (tests/desktop/), run from here so one command runs all."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not shutil.which("node"), reason="Node is not installed")
def test_the_desktop_tests():
    files = sorted(str(p) for p in (ROOT / "tests" / "desktop").glob("*.test.js"))
    done = subprocess.run(["node", "--test", *files], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="Node is not installed")
@pytest.mark.parametrize("page", ["index.html", "m/index.html"])
def test_the_web_app_scripts_load_together(tmp_path, page):
    """A page's files share one scope, the phone's too: a name declared in two of them stops the whole page."""
    import re
    web = ROOT / "swim" / "web"
    names = [n for n in re.findall(r'<script src="/([^"]+)"', (web / page).read_text()) if not n.startswith("devtools/")]
    whole = tmp_path / "all.js"
    whole.write_text("\n".join((web / n).read_text() for n in names))
    done = subprocess.run(["node", "--check", str(whole)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[:600]
