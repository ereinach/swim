"""The web app's files share one scope (index.html loads them in order): a top-level function declared in two files is
replaced by the later one without a word, and the earlier file's callers run the wrong code. The Backlog broke so:
calpanel.js's calChip replaced tasks.js's, and its drag-to-merge called thread.js's merge."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "swim" / "web"


def test_no_top_level_function_declared_twice():
    files = re.findall(r'<script src="/([^"]+\.js)"', (WEB / "index.html").read_text())
    seen, twice = {}, []
    for name in files:
        if name.startswith("vendor/"):
            continue
        for fn in re.findall(r"^(?:async\s+)?function\s*\*?\s*([\w$]+)", (WEB / name).read_text(), re.M):
            if fn in seen and seen[fn] != name:
                twice.append(f"{fn}: {seen[fn]} and {name}")
            seen.setdefault(fn, name)
    assert not twice, "declared in two files of the shared scope: " + "; ".join(twice)
