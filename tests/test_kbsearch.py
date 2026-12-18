"""Search in Knowledge (kbsearch.py): the words typed, found in the knowledge base and the folder's own Markdown."""
import shutil

import pytest
from fastapi.testclient import TestClient

from swim import auth, kbsearch, store

REAL_WHICH = shutil.which


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    def which(name, *args, **kw):  # never the real claude command
        found = REAL_WHICH(name, *args, **kw)
        return None if name == "claude" and found and not found.startswith(str(tmp_path)) else found
    monkeypatch.setattr(shutil, "which", which)
    store.init()
    (tmp_path / "shop").mkdir()
    store.add_workspace(tmp_path / "shop", "Shop", wid="shop")
    store.write_knowledge("shop", "pricing.md", "# Pricing\n\nThe free tier stops at ten threads.\nThen a paid tier.\n")
    store.write_knowledge("shop", "clients/acme.md", "# Acme\n\nThey asked about pricing on the call.\n")
    store.write_knowledge("shop", "notes.md", "# Notes\n\nLa première réunion: le café était froid.\n")
    (tmp_path / "shop" / "README.md").write_text("# Shop\n\nOur pricing page is live.\n")
    return tmp_path


def test_every_word_must_be_there_and_the_name_ranks_first(home):
    hits = kbsearch.search("shop", "pricing")
    assert [h["name"] for h in hits] == ["pricing.md", "clients/acme.md", "/README.md"]  # its name, then its text
    assert kbsearch.search("shop", "pricing paid") and [h["name"] for h in kbsearch.search("shop", "pricing paid")] == ["pricing.md"]
    assert kbsearch.search("shop", "pricing nowhere") == [] and kbsearch.search("shop", "  ") == []
    acme = kbsearch.search("shop", "acme pricing")[0]
    assert acme["name"] == "clients/acme.md" and acme["title"] == "Acme"


def test_accents_and_case_aside_and_where_the_words_are(home):
    hit, = kbsearch.search("shop", "PREMIERE cafe")
    assert hit["name"] == "notes.md" and hit["find"] == "première"  # as written: the find bar reads the page
    line, = hit["lines"]
    assert line["n"] == 3
    assert [line["text"][a:b] for a, b in line["marks"]] == ["première", "café"]


def test_a_long_line_is_cut_around_its_word(home):
    store.write_knowledge("shop", "long.md", "# Long\n\n" + "word " * 200 + "needle " + "word " * 200 + "\n")
    line, = kbsearch.search("shop", "needle")[0]["lines"]
    assert line["text"].startswith("…") and line["text"].endswith("…") and len(line["text"]) <= kbsearch.WIDTH + 2
    a, b = line["marks"][0]
    assert line["text"][a:b] == "needle"


def test_the_route(home):
    from swim.server import app
    client = TestClient(app)
    r = client.get("/api/ws/shop/knowledge-search", params={"q": "tier"})
    assert r.status_code == 200 and [h["name"] for h in r.json()] == ["pricing.md"]
