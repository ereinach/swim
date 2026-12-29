"""Mail search, on par with the mailbox's own: the mail Swim holds searched at once, bodies too, and the whole mailbox
searched by the service itself when the owner asks.

Local (`local`, the Inbox's `q`): the words typed, accents aside, in a conversation's senders, recipients, subjects
and starts, or in its bodies as kept (mail.body, one file a day in Zero's runs/mail/bodies); and a few of Gmail's
operators where cheap: `from:`, `to:`, `subject:`, `has:attachment`, `is:unread`, `is:read`, `"a phrase"`. Any other
operator is not applied here and said so (`unsupported`): the mailbox's own search takes it. The fields are only
lower-cased, and a word typed is a pattern that finds its accented forms (`rx`). Bodies are read only by a search:
each day's file is folded once (`deep`) and kept as bytes while it keeps its stat, the newest days first, LOW_MAX
bytes at most (about half of the 90 days); a word is found in it with `in`, and the offset says whose body it is in
(`_STARTS`): no file is parsed. A search reads BUDGET seconds of days not kept yet, then `warm` folds the rest in the
background, one day every PACE seconds, until the room is full; days older than that are left to the mailbox's own
search, and `partial` says how far back bodies were searched. An answer is kept while the Inbox and the bodies are the
same ones: the page asking again at each refresh costs nothing.

Remote (`remote`, on Enter or a click only): the query as typed to each mailbox the workspace reads (Gmail's `q`,
Outlook's `$search`), metadata only, mailboxes.FOUND messages a mailbox, with a token for more; one call at a time per account,
kept KEEP seconds. A conversation found that Swim does not hold is kept in memory (`_FOUND`, MOST at most) for the
workspace that found it, and mail.py opens, archives, marks and answers it as one it holds (`messages`, `mark`):
fetched whole when opened, never added to the 90-day box.

Who sees what: Zero reads every mailbox and sees every result. Another workspace (a project) sees a result only when it
already takes that conversation or someone in it (a sender of a conversation of its Inbox): when unsure, Zero only.

The quick bar's find may use the same two functions.
"""
from __future__ import annotations

import bisect
import json
import os
import re
import sys
import threading
import time
import unicodedata
from collections import OrderedDict

from . import composio, mail, store
from .mailboxes import Error, SERVICES, key

OPS = ("from", "to", "subject", "has", "is")
BUDGET = 0.3  # seconds of days not kept yet one search reads, newest first (the rest: warm)
PACE = 0.5  # seconds between two days folded in the background
LOW_MAX = 32 * 1024 * 1024  # bytes of folded day files kept between searches
KEEP = 300  # seconds a remote answer is kept
MOST = 500  # conversations found remotely kept in memory


def _plain(c: str) -> str:
    base = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
    return base if base.isascii() and base else c


_FOLD = {i: _plain(chr(i)) for i in range(0xC0, 0x250) if _plain(chr(i)) != chr(i)}  # Latin letters with accents
_FORMS: dict[str, str] = {}  # a plain letter -> its forms in lower case: "e" -> "eéèêë…"
for _i, _b in _FOLD.items():
    if len(_b) == 1 and len(chr(_i).lower()) == 1 and chr(_i).lower() != _b:
        _FORMS[_b.lower()] = _FORMS.get(_b.lower(), _b.lower()) + chr(_i).lower()


def fold(s: str) -> str:
    """Lower case, accents aside: what the owner typed, a few words. The conversations' fields are only lower-cased
    and searched with a word's pattern (rx), which finds its accented forms; the bodies are folded once (deep)."""
    s = str(s or "").lower()
    return s if s.isascii() else s.translate(_FOLD)


_RX: dict[str, re.Pattern] = {}


def rx(word: str) -> re.Pattern:
    """A folded word as a pattern on lower-cased text: each plain letter also matches its accented forms, so "equipe"
    finds "équipe" and "Équipe"."""
    hit = _RX.get(word)
    if hit is None:
        if len(_RX) > 256:
            _RX.clear()
        hit = _RX[word] = re.compile("".join(f"[{''.join(sorted(set(_FORMS[c])))}]" if c in _FORMS else re.escape(c) for c in word))
    return hit


_TOKEN = re.compile(r'(-?)(\w+):("[^"]*"|\S+)|"([^"]*)"|(\S+)')


def parse(q: str) -> dict:
    """A query cut into its operators and its free words, each folded."""
    out: dict = {op: [] for op in OPS} | {"words": [], "unsupported": []}
    for neg, op, val, phrase, word in _TOKEN.findall(q or ""):
        if op:
            val = fold(val.strip('"'))
            if neg or op.lower() not in OPS or not val:
                out["unsupported"].append(f"{neg}{op}:")
            else:
                out[op.lower()].append(val)
        elif phrase.strip():
            out["words"].append(fold(phrase.strip()))
        elif word:
            if word.startswith("-") and len(word) > 1:
                out["unsupported"].append("-")
            else:
                out["words"].append(fold(word))
    for op, ok in (("has", ("attachment",)), ("is", ("unread", "read"))):
        out["unsupported"] += [f"{op}:{v}" for v in out[op] if v not in ok]
        out[op] = [v for v in out[op] if v in ok]
    out["unsupported"] = list(dict.fromkeys(out["unsupported"]))
    return out


# ------------------------------------------------------------------ what is held, indexed per account

_IDX: dict[str, tuple] = {}  # an account -> (what it held then, {conversation: its text}, {message key: conversation})


def _index(acc: str) -> tuple[dict, dict]:
    """Each conversation of an account in lower-cased text, made again when its file changed (mail._account is the same
    object until then)."""
    held = mail._account(acc)
    hit = _IDX.get(acc)
    if hit and hit[0] is held:
        return hit[1], hit[2]
    convs: dict[str, dict] = {}
    of: dict[str, str] = {}
    for k, m in held["messages"].items():
        ck = mail._conv(m)
        of[k] = ck
        c = convs.setdefault(ck, {"from": [], "to": [], "subject": [], "text": [], "att": False})
        c["from"].append(f"{m['from'].get('name', '')} {m['from'].get('address', '')}".lower())
        c["to"].append(" ".join(f"{p.get('name', '')} {p.get('address', '')}" for p in (m.get("to") or []) + (m.get("cc") or [])).lower())
        c["subject"].append(str(m.get("subject") or "").lower())
        c["text"].append(str(m.get("snippet") or "").lower())
        c["att"] = c["att"] or bool(m.get("attachments"))
    for c in convs.values():
        for f in ("from", "to", "subject", "text"):
            c[f] = "\n".join(c[f])
        c["text"] = f"{c['from']}\n{c['subject']}\n{c['text']}"
    _IDX[acc] = (held, convs, of)
    return convs, of


_LOW: dict[str, tuple] = {}  # a day's file -> (its stat, its text folded as UTF-8, where each body starts, their keys)
_LOW_SIZE = [0]
_LOW_LOCK = threading.Lock()
_MARKS = re.compile("[\u0300-\u036f]")
# A day's file is JSON written with json.dumps' separators: `{"<key>": "<body>", "<key>": "…"}`. Inside a string a quote is
# always escaped (\"), so `{"` or `, "` then a key and `": "` starts a body and nothing else: a word found at an offset
# belongs to the last body started before it, and no file is parsed.
_STARTS = re.compile(rb'(?:^\{|, )"([^"\\]{1,64})": "')


def deep(text: str) -> bytes:
    """Text folded as fold() folds a word, at C speed (a megabyte: a tenth of a second), as UTF-8: one byte a letter
    in memory, and `in` searches it."""
    return _MARKS.sub("", unicodedata.normalize("NFKD", text.lower())).encode()


def _low(p: str) -> tuple[bytes, list[int], list[str]]:
    """A day's file folded, with where each body starts and its key; kept while it keeps its stat and there is room.
    An older day never takes a newer one's place (the files are named by their day)."""
    st = mail._stat(p)
    with _LOW_LOCK:
        hit = _LOW.get(p)
        if hit and hit[0] == st:
            return hit[1:]
    try:
        text = deep(mail._read_text(p))
    except OSError:
        return b"", [], []
    found = [(m.start(), m.group(1).decode()) for m in _STARTS.finditer(text)]
    got = (text, [o for o, _ in found], [k for _, k in found])
    with _LOW_LOCK:
        old = _LOW.pop(p, None)
        _LOW_SIZE[0] -= len(old[1]) if old else 0
        while _LOW_SIZE[0] + len(text) > LOW_MAX and _LOW and min(_LOW) < p:  # an older day makes room
            _LOW_SIZE[0] -= len(_LOW.pop(min(_LOW))[1])
        if _LOW_SIZE[0] + len(text) <= LOW_MAX:
            _LOW[p] = (st, *got)
            _LOW_SIZE[0] += len(text)
    return got


def _kept(p: str) -> bool:
    with _LOW_LOCK:
        hit = _LOW.get(p)
    return bool(hit) and hit[0] == mail._stat(p)


def _full_before(p: str) -> bool:
    """Whether the days kept fill the room and this one is older than all of them: it would be read for this search
    alone, again at the next one. Such days are left to the mailbox's own search."""
    with _LOW_LOCK:
        return bool(_LOW) and _LOW_SIZE[0] > LOW_MAX - 2 * 1024 * 1024 and p < min(_LOW)


_WARMING = threading.Event()


def warm() -> bool:
    """After a search, the days not kept yet folded in the background, newest first, one every PACE seconds, until the
    room is full: the next searches read none. One at a time; off under pytest."""
    if "PYTEST_CURRENT_TEST" in os.environ or _WARMING.is_set():
        return False
    _WARMING.set()

    def go() -> None:
        try:
            for f in sorted(mail._bodies().glob("*.json"), reverse=True):
                if _full_before(str(f)):
                    break
                if not _kept(str(f)):
                    _low(str(f))
                    time.sleep(PACE)
        except OSError:
            pass
        finally:
            _WARMING.clear()
    threading.Thread(target=go, daemon=True, name="mail-search-warm").start()
    return True


def bodies(words: list[str], of: dict[str, str], budget: float = BUDGET) -> tuple[dict[str, set], str]:
    """The conversations (of `of`, message key -> conversation) whose kept bodies hold each word, and the day the
    search stopped at when its time ran out ("" when it went through every day). The days kept cost a few
    milliseconds; the others are read within the budget, newest first."""
    hits: dict[str, set] = {w: set() for w in words}
    d = mail._bodies()
    if not words or not d.exists():
        return hits, ""
    raw = {w: deep(json.dumps(w, ensure_ascii=False)[1:-1]) for w in words}  # as the word is written in the file
    start, stop = time.monotonic(), ""
    for f in sorted(d.glob("*.json"), reverse=True):
        if not _kept(str(f)):
            if time.monotonic() - start > budget or _full_before(str(f)):
                stop = stop or f.stem
                continue  # the older days kept are still searched
            time.sleep(0)  # the pages asking meanwhile get the interpreter between two days
        text, starts, keys = _low(str(f))
        for w in words:
            at, word = text.find(raw[w]), raw[w]
            while at >= 0:
                n = bisect.bisect_right(starts, at) - 1
                if n >= 0:
                    ck = of.get(keys[n])
                    if ck:
                        hits[w].add(ck)
                    nxt = starts[n + 1] if n + 1 < len(starts) else len(text)  # this body found: on to the next one
                    at = text.find(word, nxt)
                else:
                    at = text.find(word, at + 1)
    return hits, stop


# ------------------------------------------------------------------ local

_LOCAL: OrderedDict = OrderedDict()  # (workspace, archived, query) -> (the Inbox's rows, the bodies' folder stat, keys, said)


def local(wid: str, q: str, rows: list[dict], archived: bool = False) -> tuple[set[str], dict]:
    """The keys of the Inbox's rows (`rows`, mail._made's: kept while the Inbox is) that the query finds, and what the
    page is told: `unsupported` operators, `partial` (bodies searched back to that day), the mailboxes it may ask."""
    bstat = mail._stat(mail._bodies())
    k = (wid, archived, q.strip())
    hit = _LOCAL.get(k)
    if hit and hit[0] is rows and hit[1] == bstat:
        return hit[2], hit[3]
    p = parse(q)
    convs, of = {}, {}
    for acc in mail._ticked(store.workspace(wid)):
        c, o = _index(acc)
        convs.update(c)
        of.update(o)
    shown = {r["key"] for r in rows}
    words = [w for w in p["words"] if len(w) >= 2]
    found, partial = bodies(words, {m: c for m, c in of.items() if c in shown}) if words else ({}, "")
    if partial:
        warm()
    keys = set()
    for r in rows:
        c = convs.get(r["key"]) or {}
        sender = c.get("from") or f"{r['from']} {r.get('addr', '')}".lower()
        meta = f"{c.get('text', '')}\n{sender}\n{r['subject']}\n{r['snippet']}".lower()
        if not all(rx(v).search(sender) for v in p["from"]):
            continue
        if not all(rx(v).search(c.get("to", "")) for v in p["to"]):
            continue
        if not all(rx(v).search(c.get("subject") or r["subject"].lower()) for v in p["subject"]):
            continue
        if p["has"] and not (c.get("att") or r.get("attachments")):
            continue
        if ("unread" in p["is"] and not r.get("unread")) or ("read" in p["is"] and r.get("unread")):
            continue
        if all(r["key"] in found.get(w, ()) or rx(w).search(meta) for w in p["words"]):
            keys.add(r["key"])
    said = {"unsupported": p["unsupported"], "partial": partial, "mailboxes": mailboxes(wid)}
    _LOCAL[k] = (rows, bstat, keys, said)
    while len(_LOCAL) > 16:
        _LOCAL.popitem(last=False)
    return keys, said


# ------------------------------------------------------------------ remote

def mailboxes(wid: str) -> list[dict]:
    """The mailboxes of the workspace whose service searches: each account, its service and its address."""
    return [{"account": acc, "app": app, "label": mail._me(acc) or app}
            for acc, app in mail.boxes(store.workspace(wid)).items() if hasattr(SERVICES.get(app), "search")]


_FOUND: OrderedDict[str, dict] = OrderedDict()  # a conversation's key -> {"wids", "messages", "whole"}
_REMOTE: dict[tuple, tuple] = {}  # (workspace, query, tokens) -> (when, the answer)
_ACCOUNT: dict[str, threading.Lock] = {}  # one search at a time per account


def _lock(acc: str) -> threading.Lock:
    return _ACCOUNT.setdefault(acc, threading.Lock())


def _senders(wid: str) -> set[str]:
    """The addresses that wrote in the conversations of the workspace's Inbox, the owner's own aside."""
    rows = {r["key"] for r in mail._made(wid)[2]}
    own = mail.mine()
    return {m["from"]["address"].lower() for m in mail._box(wid)["messages"].values()
            if mail._conv(m) in rows and m["from"]["address"]} - own


def _may(wid: str, ck: str, ms: list[dict], senders: set[str] | None) -> bool:
    if wid == "zero":
        return True
    return any(m["from"]["address"].lower() in (senders or set()) for m in ms)


def _register(wid: str, ck: str, ms: list[dict]) -> None:
    hit = _FOUND.get(ck)
    if hit:
        hit["wids"].add(wid)
        _FOUND.move_to_end(ck)
        return
    _FOUND[ck] = {"wids": {wid}, "messages": ms, "whole": False}
    while len(_FOUND) > MOST:
        _FOUND.popitem(last=False)


def _face(acc: str, m: dict) -> dict:
    me = mail._me(acc)
    return {**m, "key": key(acc, m["id"]), "url": m.get("url", "").replace("{me}", me or "0"), "found": True,
            "archived": m.get("app") == "gmail" and "INBOX" not in (m.get("labels") or []),
            "me": bool(me) and m["from"]["address"] == me}


def remote(wid: str, q: str, more: dict | None = None) -> dict:
    """The mailboxes' own search, one page each (`more`: account -> the token of its next page), as Inbox rows. Rows
    Swim holds link to it as they are; the others are kept to be opened (_FOUND). `more` in the answer: the tokens."""
    q = q.strip()
    if not q:
        return {"rows": [], "more": {}, "errors": []}
    boxes = mailboxes(wid)
    if more is not None:
        boxes = [b for b in boxes if more.get(b["account"])]
    k = (wid, q, json.dumps(more or {}, sort_keys=True))
    hit = _REMOTE.get(k)
    if hit and time.monotonic() - hit[0] < KEEP and all(r["key"] in _FOUND or r["held"] for r in hit[1]["rows"]):
        return hit[1]
    held = {mail._conv(m) for m in mail._box(wid)["messages"].values()}
    senders = None if wid == "zero" else _senders(wid)
    rows, tokens, errors = [], {}, []
    for b in boxes:
        acc, svc = b["account"], SERVICES[b["app"]]
        try:
            with _lock(acc):
                got, token = svc.search(acc, q, (more or {}).get(acc, ""))
        except (composio.Error, Error) as exc:
            errors.append({"mailbox": b["label"], "error": str(exc)})
            continue
        if token:
            tokens[acc] = token
        by: dict[str, list[dict]] = {}
        for m in got:
            if m.get("id") and not {"SPAM", "TRASH"} & set(m.get("labels") or []):
                m = _face(acc, m)
                by.setdefault(key(acc, m["thread"] or m["id"]), []).append(m)
        for ck, ms in by.items():
            if not _may(wid, ck, ms, senders):
                continue
            ms.sort(key=lambda m: m["date"])
            if ck not in held:
                _register(wid, ck, ms)
            last = ms[-1]
            rows.append({"key": ck, "app": b["app"], "from": last["from"]["name"] or last["from"]["address"],
                         "subject": last["subject"] or "(no subject)", "snippet": last["snippet"], "date": last["date"],
                         "count": len(ms), "unread": any(not m.get("read") for m in ms),
                         "attachments": any(m.get("attachments") for m in ms), "addr": last["from"]["address"],
                         "mailbox": b["label"], "remote": True, "held": ck in held})
    rows.sort(key=lambda r: r["date"], reverse=True)
    out = {"rows": rows, "more": tokens, "errors": errors}
    _REMOTE[k] = (time.monotonic(), out)
    for old in [x for x, (t, _) in _REMOTE.items() if time.monotonic() - t > KEEP]:
        _REMOTE.pop(old, None)
    return out


def lookup(wid: str, sid: str) -> dict | None:
    """A Gmail conversation a link names (its thread's id) that Swim does not hold: fetched from the workspace's Gmail
    mailboxes, and kept to be opened in the workspace that may see it (else Zero). One call per mailbox tried."""
    sid = sid.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{10,24}", sid):
        return None
    for b in mailboxes(wid):
        if b["app"] != "gmail":
            continue
        try:
            with _lock(b["account"]):
                got = SERVICES["gmail"].thread(b["account"], sid)
        except (composio.Error, Error):
            continue
        ms = sorted((_face(b["account"], {k: v for k, v in m.items() if k not in ("html", "text", "inline", "files")})
                     for m in got if m.get("id")), key=lambda m: m["date"])
        if not ms:
            continue
        ck = key(b["account"], ms[-1]["thread"] or sid)
        where = wid if _may(wid, ck, ms, None if wid == "zero" else _senders(wid)) else "zero"
        if where == "zero" and b["account"] not in mail.boxes(store.workspace("zero")):
            return None
        _register(where, ck, ms)
        return {"workspace": where, "key": ck}
    return None


# ------------------------------------------------------------------ what mail.py asks (mail.FOUND)

def messages(wid: str, ck: str) -> list[dict]:
    """A conversation found remotely, for the workspace that found it: its messages (copies). An Outlook one is fetched
    whole once, its bodies in (Gmail's is fetched whole by mail.whole_conversation)."""
    hit = _FOUND.get(ck)
    if not hit or wid not in hit["wids"]:
        return []
    last = hit["messages"][-1]
    svc = SERVICES.get(last.get("app", ""))
    if not hit["whole"] and hasattr(svc, "found"):
        try:
            with _lock(last["account"]):
                got = svc.found(last["account"], last["thread"])
            if got:
                was = {m["id"]: m for m in hit["messages"]}
                hit["messages"] = sorted((_face(last["account"], {**m, **({"read": True} if was.get(m["id"], {}).get("read") else {})})
                                          for m in got), key=lambda m: m["date"])
            hit["whole"] = True
        except (composio.Error, Error) as exc:
            print(f"[mailsearch] could not fetch {ck} whole: {exc}", file=sys.stderr)
    return [dict(m) for m in hit["messages"]]


def mark(ms: list[dict], fields: dict) -> list[dict]:
    """What mail._mark sets (read, archived) on messages found remotely, set in memory; the others are given back."""
    rest = []
    for m in ms:
        hit = _FOUND.get(mail._conv(m)) if m.get("found") else None
        if not hit:
            rest.append(m)
            continue
        for x in hit["messages"]:
            if x["key"] == m["key"]:
                x.update({f: v for f, v in fields.items() if f in ("read", "archived")})
    return rest


def forget() -> None:
    """Everything kept let go (tests)."""
    for d in (_IDX, _LOW, _LOCAL, _FOUND, _REMOTE):
        d.clear()
    _LOW_SIZE[0] = 0

