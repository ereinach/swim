"""The storybook (swim/web/storybook.html): every script it loads is there, and its samples are what the parsers make now."""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "swim" / "web"


def test_every_script_and_style_it_loads_is_there():
    html = (WEB / "storybook.html").read_text()
    for src in re.findall(r'(?:src|href)="([^"]+)"', html):
        if src.startswith("http"):
            continue
        assert (WEB / src).is_file(), src


def test_samples_are_up_to_date(tmp_path, monkeypatch):
    """Run scripts/storybook.py into a copy and compare: a block whose syntax or fields changed asks for it to run again."""
    kept = json.loads((WEB / "storybook" / "samples.json").read_text())
    sys.path.insert(0, str(ROOT / "scripts"))
    import storybook
    monkeypatch.setattr(storybook, "OUT", tmp_path / "samples.json")
    assert storybook.main() == 0
    fresh = json.loads((tmp_path / "samples.json").read_text())
    for a, b in zip(kept["stories"], fresh["stories"]):
        a["message"].pop("products", None), b["message"].pop("products", None)  # the day a price was "seen" is relative to today
    assert kept == fresh, "the storybook's samples are stale: run `uv run python scripts/storybook.py`"


def test_each_card_story_makes_its_card():
    sys.path.insert(0, str(ROOT / "scripts"))
    import storybook
    data = json.loads((WEB / "storybook" / "samples.json").read_text())
    for s in data["stories"]:
        if s["group"] == "cards" and s["title"] != "Post":
            assert set(s["message"]) - {"text"}, f"{s['title']} made no card"
