"""Search in Knowledge: the words typed, found in the knowledge base and the workspace folder's own Markdown files.

No index and no model: the files are few and small, so each search reads them (each kept by `store.read_json`'s
rule, its stat: `_text`). A file matches when every word is in its path or its text, accents and case aside.
Best first: words in its name, then in its title, then the whole phrase, then how often. Each hit carries a few
lines around the words (`lines`), and `find`, what the page's find bar should look for once the file is open.
Standard library only."""
from __future__ import annotations

import math
import re
import unicodedata
from pathlib import Path

from . import store

MOST = 40            # hits given back
LINES = 3            # lines shown per hit
WIDTH = 180          # characters shown per line
BIG = 1_000_000      # a text file larger than this is searched by its name only
_kept: dict[str, tuple[tuple, str]] = {}


def fold(s: str) -> str:
    """Lower case without accents, one character for one, so a place in the folded text is the same in the text."""
    out = []
    for c in s:
        if c.isascii():
            out.append(c.lower())
            continue
        d = unicodedata.normalize("NFKD", c)
        out.append((next((x for x in d if not unicodedata.combining(x)), c)).lower()[:1] or c)
    return "".join(out)


def words(q: str) -> list[str]:
    return list(dict.fromkeys(w for w in re.split(r"\s+", fold(q).strip()) if w))


def _text(p: Path) -> str:
    """A file's text, kept while its stat does not change."""
    try:
        st = p.stat()
    except OSError:
        return ""
    key, stamp = str(p), (st.st_mtime_ns, st.st_size)
    got = _kept.get(key)
    if got and got[0] == stamp:
        return got[1]
    text = "" if st.st_size > BIG else p.read_text(encoding="utf-8", errors="replace")
    _kept[key] = (stamp, text)
    return text


def _files(wid: str):
    """(where it opens in Knowledge, its path shown, the file, whether it is text): the knowledge base, then the folder's."""
    kb = store.state_dir(wid) / "knowledge"
    for f in store.list_knowledge(wid):
        p = kb / f["name"]
        yield f["name"], f["name"], p, p.suffix.lower() in store.TEXT_KINDS
    try:
        docs = store.list_docs(wid)
    except Exception:   # a folder git cannot read: the knowledge base alone
        docs = []
    root = Path(store.workspace(wid)["path"])
    for d in docs:
        yield "/" + d["path"], d["path"], root / d["path"], True


def _line(text: str, folded: str, ws: list[str]) -> dict:
    """One line cut to WIDTH around its first word, and where the words are in what is shown (`marks`: start, end)."""
    start = 0
    if len(text) > WIDTH:
        at = min((i for i in (folded.find(w) for w in ws) if i >= 0), default=0)
        start = max(0, min(at - WIDTH // 3, len(text) - WIDTH))
    end = start + WIDTH
    shown, low, base = text[start:end].strip(), folded[start:end].strip(), (1 if start else 0)
    marks = []
    for w in ws:
        i = low.find(w)
        while i >= 0:
            marks.append([i + base, i + base + len(w)])
            i = low.find(w, i + len(w))
    marks.sort()
    joined = []   # overlapping words are one mark
    for a, b in marks:
        if joined and a <= joined[-1][1]:
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    return {"text": ("…" if start else "") + shown + ("…" if end < len(text) else ""), "marks": joined}


def search(wid: str, q: str) -> list[dict]:
    ws = words(q)
    if not ws:
        return []
    phrase = " ".join(ws)
    hits = []
    for opens, shown, p, is_text in _files(wid):
        name = fold(shown)
        text = _text(p) if is_text else ""
        low = fold(text)
        if not all(w in name or w in low for w in ws):
            continue
        title = next((l.strip("# ").strip() for l in text.splitlines() if l.strip()), "")[:120]
        ftitle = fold(title)
        count = sum(low.count(w) for w in ws)
        score = (5 * sum(w in name for w in ws) + 3 * sum(w in ftitle for w in ws)
                 + (4 if len(ws) > 1 and phrase in low else 0) + math.log1p(count))
        lines, raw = [], text.splitlines()
        first = next((n for n, l in enumerate(raw) if l.strip()), -1)   # the title, already shown
        for n, l in enumerate(low.splitlines()):
            if n != first and n < len(raw) and raw[n].strip() and any(w in l for w in ws):
                lines.append({"n": n + 1, **_line(raw[n], l, ws)})
                if len(lines) >= LINES:
                    break
        find = phrase if phrase in low else max((w for w in ws if w in low), key=len, default="")
        at = low.find(find) if find else -1
        find = text[at:at + len(find)] if at >= 0 else ""   # as written, accents and all: the find bar reads the page
        hits.append({"name": opens, "path": shown, "title": title, "lines": lines, "count": count,
                     "find": find, "score": round(score, 3)})
    hits.sort(key=lambda h: (-h["score"], h["name"].startswith("/"), h["path"]))   # a tie: the knowledge base first
    return hits[:MOST]
