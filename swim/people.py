"""People: who the owner knows, what is known about them, and every interaction.

People are kept once, for every workspace, in Zero's state:

    .swim/people/<id>.json                      one person
    .swim/people/interactions/<yyyy-mm>.jsonl   one line per interaction, filed by its month
    .swim/people/merges.jsonl                   every merge, with the record that was folded in
    .swim/people/removed.json                   source cards the owner deleted: not imported again

A person is a record with typed links: to workspaces (`workspaces`), to other people (`relations`)
and, through interactions, to threads. That is the graph; there is no graph database.

Three kinds of write:
- the owner, or Main on the owner's word, edits a person (`create`, `update`). A fact they set is
  theirs (`own`): no source changes it afterwards.
- a source (this Mac's Contacts, a LinkedIn export, later a connected tool) says what it sees
  (`observe`). It fills what is empty, adds addresses, and changes a fact only when the source itself
  saw it change. What a fact was before is kept in `history`.
- an interaction is logged (`log`): a dated entry with one or more people. "Last contact" and who
  is due are computed from these, never typed. A thread the person came up in leaves one too, written
  when its history is (`mentioned`, portrait.py).

What we know about someone (`known`) is a few lines a step writes from all of this (portrait.py).
The people the owner could add are in the directory (directory.py), not here.

Two records become one person on their own only when they share an email, a phone or a profile URL
and their names agree. The same name alone is never enough: those pairs are listed by `duplicates`
for the owner to settle.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import secrets
import subprocess
import sys
import unicodedata
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from . import store

FACTS = ("name", "company", "role", "city", "birthday", "notes")  # one value each
LISTS = ("emails", "phones", "links", "tags")  # several values each
_STOP = set("a an and at by for from i in is me my of on or the to we who with le la les de des du un une et au avec qui que".split())


class Known(Exception):
    """Raised instead of adding someone who may already be there. `people` are who it could be."""

    def __init__(self, people: list[dict]):
        super().__init__("already known")
        self.people = people


# ------------------------------------------------------------------- files

def _dir() -> Path:
    return store.home() / "zero" / ".swim" / "people"


_cache: dict[str, tuple] = {}


def _read(path: Path, parse):
    """A file's parsed content, read again only when the file changed. Shared: never change it."""
    try:
        st = path.stat()
    except FileNotFoundError:
        _cache.pop(str(path), None)
        return None
    key = (st.st_mtime_ns, st.st_size)
    hit = _cache.get(str(path))
    if not hit or hit[0] != key:
        hit = _cache[str(path)] = (key, parse(path.read_text(encoding="utf-8")))
    return hit[1]


def _lines(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _write_lines(path: Path, rows: list[dict]) -> None:
    store.write_atomic(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    _cache.pop(str(path), None)


def _path(pid: str) -> Path:
    if not re.fullmatch(r"p-[0-9a-f]{8}", pid or ""):
        raise KeyError(pid)
    return _dir() / f"{pid}.json"


def everyone() -> list[dict]:
    """Every person. The records are shared with the cache: read them, never change them."""
    return [p for p in (_read(f, json.loads) for f in _dir().glob("p-*.json")) if p]


def get(pid: str) -> dict:
    """One person, as a copy that is safe to change."""
    p = _read(_path(pid), json.loads)
    if p is None:
        raise KeyError(pid)
    return json.loads(json.dumps(p))


def _save(p: dict) -> dict:
    p["updated"] = store.now()
    store.write_json(_path(p["id"]), p)
    _cache.pop(str(_path(p["id"])), None)
    return p


def _new() -> dict:
    return {"id": "p-" + secrets.token_hex(4), "name": "", "company": "", "role": "", "city": "", "birthday": "",
            "notes": "", "emails": [], "phones": [], "links": [], "tags": [], "every": 0, "workspaces": [],
            "relations": [], "refs": [], "own": [], "sources": [], "history": [], "distinct": [], "known": {},
            "created": store.now(), "updated": store.now()}


# ---------------------------------------------------------------- matching

@lru_cache(maxsize=100_000)
def _plain(text: str) -> str:
    """Lower case, no accents, no punctuation: what matching and search compare."""
    text = unicodedata.normalize("NFKD", text or "").casefold()
    return " ".join("".join(c if c.isalnum() else " " for c in text if not unicodedata.combining(c)).split())


def _phone(v: str) -> str:
    digits = re.sub(r"\D", "", v)
    return digits[-9:] if len(digits) >= 7 else ""  # the end of the number: +33 6 12… and 06 12… are one phone


def _url(v: str) -> str:
    v = re.sub(r"[?#].*$", "", re.sub(r"^[a-z]+://", "", v.strip().lower())).rstrip("/")
    v = re.sub(r"^(www\.|[a-z]{2}\.(?=linkedin\.com))", "", v)
    return v if "/" in v else ""  # a bare site is a company's, not a person's


def profile(v: str) -> str:
    """A profile's address as People compares it (`linkedin.com/in/ada`), or "" when it is not one."""
    return _url(str(v or "")) if v else ""


def by_link() -> dict[str, dict]:
    """Every person, by each profile address on their record. Shared with the cache: read only."""
    return {_url(v): p for p in everyone() for v in p.get("links") or [] if _url(v)}


_KEY = {"emails": str.lower, "phones": lambda v: _phone(v) or v, "links": lambda v: _url(v) or v.lower(), "tags": str.casefold}


def _union(kind: str, old: list, new: list) -> list:
    key = _KEY.get(kind, str)
    seen, out = {key(v) for v in old}, list(old)
    for v in new:
        v = str(v).strip()
        if v and key(v) not in seen:
            seen.add(key(v))
            out.append(v)
    return out


def _keys(p: dict) -> set[str]:
    """The addresses that can tell this person from anyone else."""
    out = ({"email " + v.strip().lower() for v in p.get("emails", []) if "@" in v}
           | {"phone " + _phone(v) for v in p.get("phones", []) if _phone(v)}
           | {"link " + _url(v) for v in p.get("links", []) if _url(v)})
    return out


def _agree(a: str, b: str) -> bool:
    """Two names that can be one person's: one holds every word of the other."""
    x, y = set(_plain(a).split()), set(_plain(b).split())
    return not x or not y or x <= y or y <= x


def _clean(fields: dict) -> dict:
    """The known fields only, trimmed; lists without blanks or repeats."""
    out = {k: str(fields[k]).strip() if k == "notes" else " ".join(str(fields[k]).split())
           for k in FACTS if fields.get(k) is not None}
    for k in LISTS:
        if fields.get(k) is not None:
            vals = fields[k] if isinstance(fields[k], list) else re.split(r"[,\n]", str(fields[k]))
            out[k] = _union(k, [], vals)
    return out


def _set(p: dict, field: str, value: str, by: str) -> None:
    """Set one fact, keeping what it was."""
    was = p.get(field, "")
    if was and was != value and field != "notes":
        p["history"].append({"date": store.now(), "field": field, "was": was, "now": value, "by": by})
    p[field] = value


# ------------------------------------------------------------ interactions

def interactions() -> list[dict]:
    """Every interaction, newest first. Shared with the cache: read only."""
    out = [i for f in (_dir() / "interactions").glob("*.jsonl") for i in (_read(f, _lines) or [])]
    out.sort(key=lambda i: (i["date"], i["created"]), reverse=True)
    return out


def _date(v: str) -> str:
    v = str(v or "").strip() or date.today().isoformat()
    try:
        datetime.fromisoformat(v)
    except ValueError:
        raise ValueError("a date is written YYYY-MM-DD")
    return v


def _entry(people: list[str], summary: str, when: str, channel: str, workspace: str, thread: str,
           source: str, ref: str, cite: list[str] | None = None) -> dict:
    return {"id": "i-" + secrets.token_hex(5), "date": _date(when), "people": people,
            "channel": _plain(str(channel or ""))[:20] or "other", "summary": summary.strip(),
            "workspace": workspace, "thread": thread, "source": source, "ref": ref, "cite": cite or [], "created": store.now()}


def _cites(cite) -> list[str]:
    """The pointers an interaction gives to where it happened (sources.py): references, or web addresses."""
    from . import sources
    out = []
    for c in [cite] if isinstance(cite, str) else list(cite or []):
        c = str(c).strip()
        if not c:
            continue
        if not re.match(r"https?://\S+$", c):
            sources.parse(c)  # raises on what is not a reference
        out.append(c)
    return list(dict.fromkeys(out))


def _append(rows: list[dict]) -> None:
    months: dict[str, list[dict]] = {}
    for r in rows:
        months.setdefault(r["date"][:7], []).append(r)
    for month, new in months.items():
        path = _dir() / "interactions" / f"{month}.jsonl"
        _write_lines(path, list(_read(path, _lines) or []) + new)


def log(people: list[str], summary: str, when: str = "", channel: str = "other", workspace: str = "",
        thread: str = "", source: str = "you", cite=None) -> dict:
    """Log one interaction with one or more people. They become linked to the workspace it happened in.
    `summary` says what it was about (its subjects, not what was said: that is in the source), `cite` where
    it happened, one or more pointers to the passages (sources.py)."""
    ids = list(dict.fromkeys(people))
    if not ids:
        raise ValueError("an interaction is with at least one person")
    if not summary.strip():
        raise ValueError("say what happened")
    try:
        cites = _cites(cite)
    except KeyError as exc:
        raise ValueError(str(exc)) from None
    if workspace:
        store.workspace(workspace)
    with store.lock:
        it = _entry(ids, summary, when, channel, workspace, thread, source, "", cites)
        for pid in ids:
            p = get(pid)
            if workspace and workspace != "zero" and workspace not in p["workspaces"]:
                p["workspaces"].append(workspace)
                _save(p)
        _append([it])
    store.commit("zero", f"Log: {summary.strip()[:60]}")
    _changed(ids)
    return it


def _changed(ids) -> None:
    """Something new about these people: what we know about them is written again in a while."""
    from . import portrait
    for pid in ids:
        portrait.soon(pid)


def mentioned(wid: str, tid: str, lines: list[tuple[str, str]]) -> None:
    """The lines a thread leaves in its people's timelines, in place of the ones it left before."""
    ref, gone = f"{wid}/{tid}", False
    with store.lock:
        for f in (_dir() / "interactions").glob("*.jsonl"):
            rows = _read(f, _lines) or []
            if any(r.get("source") == "thread" and r.get("ref") == ref for r in rows):
                _write_lines(f, [r for r in rows if not (r.get("source") == "thread" and r.get("ref") == ref)])
                gone = True
        new = [_entry([pid], line, "", "thread", "" if wid == "zero" else wid, tid, "thread", ref)
               for pid, line in lines if _path(pid).exists()]
        _append(new)
    if new or gone:
        store.commit("zero", f"Threads in timelines: {tid}")


def weekly(monday: str, lines: list[tuple[str, str, str, str]]) -> None:
    """A week's line in each person's timeline, (person, line, last day, channel), in place of the one that week
    left before (weekly.py). Only for the people given: the others keep theirs."""
    ref = f"week:{monday}"
    mine = {pid for pid, _, _, _ in lines}
    with store.lock:
        for f in (_dir() / "interactions").glob("*.jsonl"):
            rows = _read(f, _lines) or []
            gone = [r for r in rows if r.get("source") == "week" and r.get("ref") == ref and set(r["people"]) & mine]
            if gone:
                _write_lines(f, [r for r in rows if r not in gone])
        _append([_entry([pid], line, day, channel, "", "", "week", ref) for pid, line, day, channel in lines if _path(pid).exists()])
    if lines:
        store.commit("zero", f"Week of {monday} in timelines")
        _changed(mine)


def know(pid: str, lines: list[str], mark: str) -> None:
    """Keep what we know about a person, and the mark of what it was written from."""
    with store.lock:
        p = get(pid)
        p["known"] = {"lines": lines, "mark": mark, "at": store.now()}
        store.write_json(_path(pid), p)  # not `_save`: the person was not edited
        _cache.pop(str(_path(pid)), None)
    store.commit("zero", f"What we know: {p['name']}")


def unlog(iid: str) -> None:
    with store.lock:
        for f in (_dir() / "interactions").glob("*.jsonl"):
            rows = _read(f, _lines) or []
            if any(r["id"] == iid for r in rows):
                _write_lines(f, [r for r in rows if r["id"] != iid])
                break
        else:
            raise KeyError(iid)
    store.commit("zero", "Remove an interaction")


def _last() -> dict[str, str]:
    """Each person's latest interaction date."""
    out: dict[str, str] = {}
    for i in interactions():
        for pid in i["people"]:
            out.setdefault(pid, i["date"])
    return out


# ------------------------------------------------------- reading and search

def summary(p: dict, last: dict[str, str]) -> dict:
    """A person as a row. `due_in` is the days left before it is time to get in touch: 0 or less is due."""
    seen, due = last.get(p["id"], ""), None
    if p.get("every"):
        due = p["every"] - (date.today() - date.fromisoformat(seen[:10])).days if seen else 0
    return {k: p[k] for k in ("id", "name", "company", "role", "city", "tags", "workspaces", "every")} | {"last": seen, "due_in": due}


def find(q: str = "", ws: str = "", due: bool = False, limit: int = 200) -> dict:
    """People by name, or best match first when `q` is given. `ws` keeps those linked to a workspace."""
    people, last = everyone(), _last()
    if ws and ws != "zero":
        people = [p for p in people if ws in p["workspaces"]]
    people = _rank(people, q) if q.strip() else sorted(people, key=lambda p: _plain(p["name"]))
    rows = [summary(p, last) for p in people]
    if due:
        rows = sorted((r for r in rows if r["due_in"] is not None and r["due_in"] <= 0), key=lambda r: r["due_in"])
    return {"people": rows[:max(1, limit)], "total": len(rows)}


def _rank(people: list[dict], q: str) -> list[dict]:
    """Search names, companies, roles, tags, addresses, notes and what was said. A word matches the
    start of a word; the more of the query's words a person matches, the higher they come."""
    words = [w for w in _plain(q).split() if w not in _STOP] or _plain(q).split()
    said: dict[str, str] = {}
    for i in interactions():
        for pid in i["people"]:
            said[pid] = said.get(pid, "") + " " + i["summary"]
    scored = []
    for p in people:
        texts = [(8, p["name"]), (4, " ".join([p["company"], p["role"], p["city"], *p["tags"]])),
                 (4, " ".join(p["emails"] + p["phones"] + p["links"])),
                 (2, p["notes"] + " " + " ".join(r.get("kind", "") for r in p["relations"])), (1, said.get(p["id"], ""))]
        texts = [(weight, " " + _plain(t)) for weight, t in texts]
        best = [max((weight for weight, t in texts if " " + w in t), default=0) for w in words]
        if any(best):
            scored.append((-sum(1 for b in best if b), -sum(best), _plain(p["name"]), p))
    return [s[3] for s in sorted(scored, key=lambda s: s[:3])]


# Webmails and the like: many strangers write from them, so someone in People there says nothing of the others.
FREE = {
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.fr", "hotmail.co.uk", "live.com", "live.ca",
    "live.fr", "msn.com", "yahoo.com", "yahoo.fr", "yahoo.ca", "yahoo.co.uk", "ymail.com", "icloud.com", "me.com",
    "mac.com", "aol.com", "proton.me", "protonmail.com", "pm.me", "gmx.com", "gmx.de", "gmx.fr", "gmx.net", "web.de",
    "mail.com", "yandex.com", "yandex.ru", "zoho.com", "fastmail.com", "hey.com", "tutanota.com", "qq.com", "163.com",
    "orange.fr", "free.fr", "sfr.fr", "laposte.net", "wanadoo.fr", "videotron.ca", "sympatico.ca", "bell.net",
    "rogers.com", "shaw.ca", "telus.net", "comcast.net", "verizon.net", "att.net", "linkedin.com", "whatsapp.net",
}


def domain(address: str) -> str:
    """The domain of an email address, lowercased, or ""."""
    a = (address or "").strip()
    return a.rsplit("@", 1)[-1].lower() if "@" in a else ""


def known_domains() -> set[str]:
    """The domains someone in People writes from, but webmails' (FREE): mail from them is not from a stranger, and
    never cold (mailread.py, solicit.py)."""
    return {d for p in everyone() for e in p.get("emails") or [] if (d := domain(e)) and d not in FREE}


def at_domain(d: str) -> list[dict]:
    """The people with an address at a domain, by name."""
    d = d.strip().lstrip("@").lower()
    return sorted((p for p in everyone() if any(domain(e) == d for e in p.get("emails") or [])),
                  key=lambda p: (p.get("name") or "").casefold())


def drop_domain(d: str) -> dict:
    """Take a domain out of People, so its mail is read as a stranger's again: each person whose addresses are all
    there is removed (as `delete` does), the others keep their other addresses. Returns who went and who stayed."""
    d = d.strip().lstrip("@").lower()
    if not d or d in FREE:
        raise ValueError(f"{d or 'that'} is a webmail: its people are not one organisation")
    gone, kept = [], []
    for p in at_domain(d):
        rest = [e for e in p.get("emails") or [] if domain(e) != d]
        if rest:
            update(p["id"], {"emails": rest})
            kept.append(p["name"])
        else:
            delete(p["id"])
            gone.append(p["name"])
    return {"domain": d, "removed": gone, "kept": kept}


def view(pid: str) -> dict:
    """One person with their timeline, their links in both directions and the merges that can be undone."""
    p, names = get(pid), {x["id"]: x["name"] for x in everyone()}
    who = lambda ids: [{"id": x, "name": names[x]} for x in ids if x in names and x != pid]
    doms = [d for d in dict.fromkeys(domain(e) for e in p.get("emails") or []) if d and d not in FREE]
    return {**p, **summary(p, _last()),
            "domains": [{"domain": d, "people": len(at_domain(d))} for d in doms],
            "interactions": [{**i, "with": who(i["people"])} for i in interactions() if pid in i["people"]],
            "relations": [{**r, "name": names.get(r["to"], "")} for r in p["relations"] if r["to"] in names],
            "incoming": [{"id": x["id"], "name": x["name"], "kind": r.get("kind", "")}
                         for x in everyone() for r in x["relations"] if r["to"] == pid],
            "merges": [{"id": m["id"], "date": m["date"], "name": m["dropped"]["name"]}
                       for m in (_read(_dir() / "merges.jsonl", _lines) or []) if m["kept"] == pid]}


# ------------------------------------------------- the owner's own writes

def _maybe(f: dict) -> list[dict]:
    """Who a new person could already be: a shared address, or names that agree."""
    keys, last = _keys(f), _last()
    return [summary(p, last) for p in everyone()
            if keys & _keys(p) or (_plain(f.get("name", "")) and _agree(p["name"], f["name"]))]


def _links(p: dict, changes: dict) -> None:
    if changes.get("link") and changes["link"] != "zero" and changes["link"] not in p["workspaces"]:
        store.workspace(changes["link"])
        p["workspaces"].append(changes["link"])
    if changes.get("every") is not None:
        p["every"] = max(0, int(changes["every"]))
    if changes.get("workspaces") is not None:
        p["workspaces"] = [w for w in dict.fromkeys(changes["workspaces"]) if w != "zero" and store.workspace(w)]
    if changes.get("relations") is not None:
        p["relations"] = [{"to": r["to"], "kind": " ".join(str(r.get("kind", "")).split())}
                          for r in changes["relations"] if r.get("to") != p["id"] and _path(r.get("to", "")).exists()]
    if changes.get("refs") is not None:  # links no field holds (links.py); a person is everyone's: any workspace's things
        from . import links
        try:
            p["refs"] = links.check_refs("zero", changes["refs"], links.uri("person", p["id"]),
                                         [("related", links.uri("person", r["to"])) for r in p["relations"]],
                                         changes.get("by") or "you", {x["href"] for x in p.get("refs") or []})
        except links.Unknown as why:
            raise ValueError(str(why)) from None


def create(fields: dict, by: str = "you", force: bool = False) -> dict:
    """Add a person by hand. Raises `Known` when they may already be there, unless `force`."""
    f = _clean(fields)
    if not f.get("name"):
        raise ValueError("a person needs a name")
    with store.lock:
        maybe = [] if force else _maybe(f)
        if maybe:
            raise Known(maybe)
        p = {**_new(), **f}
        p["own"] = [k for k in FACTS if f.get(k)]
        _links(p, fields)
        _save(p)
    store.commit("zero", f"Add person: {p['name']} ({by})")
    return p


def update(pid: str, changes: dict, by: str = "you") -> dict:
    """Edit a person. Facts set here are the owner's from now on; lists are replaced as a whole.
    `note` adds one dated line to the notes without touching the rest."""
    f = _clean(changes)
    with store.lock:
        p = get(pid)
        if changes.get("note"):
            f["notes"] = (p["notes"].rstrip() + "\n\n" if p["notes"].strip() else "") + f"{date.today().isoformat()}: {str(changes['note']).strip()}"
        for k in FACTS:
            if k in f:
                _set(p, k, f[k], by)
                p["own"] = [x for x in p["own"] if x != k] + ([k] if f[k] else [])
        for k in LISTS:
            if k in f:
                p[k] = f[k]
        _links(p, changes)
        if not p["name"]:
            raise ValueError("a person needs a name")
        _save(p)
    store.commit("zero", f"Update person: {p['name']} ({by})")
    if any(k in f for k in FACTS):
        _changed([pid])
    return p


def delete(pid: str) -> None:
    """Remove a person, their place in interactions and the links to them. Their source cards are
    remembered so that the next import does not bring them back."""
    with store.lock:
        p = get(pid)
        removed = store.read_json(_dir() / "removed.json", []) + [[s["source"], s["id"]] for s in p["sources"]]
        store.write_json(_dir() / "removed.json", removed)
        _repoint(pid, None)
        _path(pid).unlink()
        _cache.pop(str(_path(pid)), None)
    store.commit("zero", f"Remove person: {p['name']}")


def _repoint(old: str, new: str | None) -> list[list]:
    """Replace `old` by `new` (or by nobody) in every interaction and relation. Returns the
    interactions changed, each with whether `new` was already in it."""
    moved = []
    for f in (_dir() / "interactions").glob("*.jsonl"):
        rows = _read(f, _lines) or []
        if not any(old in r["people"] for r in rows):
            continue
        out = []
        for r in rows:
            if old in r["people"]:
                moved.append([r["id"], new in r["people"]])
                r = {**r, "people": list(dict.fromkeys(x if x != old else new for x in r["people"] if x != old or new))}
            if r["people"]:
                out.append(r)
        _write_lines(f, out)
    for o in everyone():
        if o["id"] not in (old, new) and any(r["to"] == old for r in o["relations"]):
            o = get(o["id"])
            o["relations"] = [{**r, "to": new} if r["to"] == old else r for r in o["relations"] if r["to"] != old or new]
            _save(o)
    return moved


# ------------------------------------------------------------- duplicates

def _card(p: dict) -> dict:
    return {k: p[k] for k in ("id", "name", "company", "role", "city", "emails", "phones", "links", "created")} | {
        "sources": sorted({s["source"] for s in p["sources"]})}


def duplicates() -> list[dict]:
    """Pairs that may be one person: the same name, or a shared address. The owner says which they are."""
    groups: dict[str, list[dict]] = {}
    for p in everyone():
        words = _plain(p["name"]).split()
        for k in _keys(p) | ({"name " + " ".join(sorted(words))} if len(words) > 1 else set()):
            groups.setdefault(k, []).append(p)
    seen, out = set(), []
    for k, group in groups.items():
        if len(group) > 6:  # an address shared by many is a switchboard, not a person
            continue
        for n, a in enumerate(group):
            for b in group[n + 1:]:
                pair = tuple(sorted((a["id"], b["id"])))
                if pair not in seen and b["id"] not in a["distinct"] and a["id"] not in b["distinct"]:
                    seen.add(pair)
                    # `a` is the one a merge keeps: the card the owner wrote on, else the older one
                    first, other = sorted((a, b), key=lambda x: (not x["own"], x["created"], x["id"]))
                    out.append({"a": _card(first), "b": _card(other), "why": "same " + k.split()[0]})
    return out


def distinct(a: str, b: str) -> None:
    """The owner says these are two people: they are not proposed again."""
    with store.lock:
        for x, y in ((a, b), (b, a)):
            p = get(x)
            _path(y)
            p["distinct"] = list(dict.fromkeys(p["distinct"] + [y]))
            _save(p)
    store.commit("zero", "Two different people")


def merge(keep: str, drop: str, by: str = "you") -> dict:
    """Make two records one person: `keep` takes everything `drop` has. The record folded in is
    kept whole in merges.jsonl, with what the other took from it, so `unmerge` can bring it back."""
    if keep == drop:
        raise ValueError("pick two different people")
    with store.lock:
        a, b = get(keep), get(drop)
        m = {"id": "m-" + secrets.token_hex(4), "date": store.now(), "by": by, "kept": keep, "dropped": b,
             "was": {}, "owned": [], "added": {}}
        for k in (*FACTS, "every"):
            theirs = k in b["own"] and k not in a["own"]  # what the owner wrote wins, whichever card it was on
            if b[k] and b[k] != a[k] and (not a[k] or (theirs and k != "notes")):
                m["was"][k], a[k] = a[k], b[k]
            elif k == "notes" and b[k] and b[k] != a[k]:
                a[k] = a[k].rstrip() + "\n\n" + b[k]
            if theirs and a[k] == b[k]:
                a["own"].append(k)
                m["owned"].append(k)
        for k in (*LISTS, "workspaces"):
            both = _union(k, a[k], b[k])
            m["added"][k], a[k] = both[len(a[k]):], both
        m["added"]["relations"] = [r for r in b["relations"] if r["to"] != keep and r not in a["relations"]]
        a["relations"] += m["added"]["relations"]
        a["sources"] += b["sources"]
        a["history"] = sorted(a["history"] + b["history"], key=lambda h: h["date"])
        a["distinct"] = [x for x in dict.fromkeys(a["distinct"] + b["distinct"]) if x not in (keep, drop)]
        m["moved"] = _repoint(drop, keep)
        _save(a)
        _path(drop).unlink()
        _cache.pop(str(_path(drop)), None)
        log_path = _dir() / "merges.jsonl"
        _write_lines(log_path, list(_read(log_path, _lines) or []) + [m])
    store.commit("zero", f"Merge {b['name']} into {a['name']}")
    return a


def unmerge(mid: str) -> dict:
    """Undo a merge. The person folded in comes back as they were and takes back what was theirs:
    addresses, source cards, interactions. The two are not proposed as duplicates again. What was
    written on the kept person since stays there, as do links other people had to the one folded in."""
    with store.lock:
        log_path = _dir() / "merges.jsonl"
        merges = list(_read(log_path, _lines) or [])
        m = next((x for x in merges if x["id"] == mid), None)
        if not m:
            raise KeyError(mid)
        a, b = get(m["kept"]), m["dropped"]
        a["own"] = [k for k in a["own"] if not (k in m["owned"] and a[k] == b[k])]
        for k, was in m["was"].items():
            if a[k] == b[k]:  # not rewritten since
                a[k] = was
        if b["notes"] and "notes" not in m["was"]:
            a["notes"] = a["notes"].replace("\n\n" + b["notes"], "")
        for k, vals in m["added"].items():
            a[k] = [v for v in a[k] if v not in vals]
        theirs = [(s["source"], s["id"]) for s in b["sources"]]
        a["sources"] = [s for s in a["sources"] if (s["source"], s["id"]) not in theirs]
        a["history"] = [h for h in a["history"] if h not in b["history"]]
        a["distinct"] = list(dict.fromkeys(a["distinct"] + [b["id"]]))
        b = {**b, "distinct": list(dict.fromkeys(b["distinct"] + [a["id"]]))}
        moved = {iid: both for iid, both in m["moved"]}
        for f in (_dir() / "interactions").glob("*.jsonl"):
            rows = _read(f, _lines) or []
            if any(r["id"] in moved for r in rows):
                back = lambda r: r["people"] + [b["id"]] if moved[r["id"]] else [b["id"] if x == a["id"] else x for x in r["people"]]
                _write_lines(f, [{**r, "people": back(r)} if r["id"] in moved else r for r in rows])
        _save(a)
        store.write_json(_path(b["id"]), b)
        _cache.pop(str(_path(b["id"])), None)
        _write_lines(log_path, [x for x in merges if x["id"] != mid])
    store.commit("zero", f"Undo the merge of {b['name']} into {a['name']}")
    return b


# ---------------------------------------------------------------- sources

def observe(source: str, records: list[dict]) -> dict:
    """What a source sees: one record per person it knows, each with the source's own `id` for them.

    A record joins the person already tied to that id, else the one person who shares an address with
    it under a name that agrees, else it is a new person. Two cards the source lists side by side are
    never folded together. A record may carry `interactions` (date, channel, summary, ref).
    """
    source = _plain(source).replace(" ", "-") or "source"
    out = {"added": 0, "updated": 0, "same": 0, "skipped": 0}
    with store.lock:
        people = {p["id"]: p for p in everyone()}
        by_src = {(s["source"], s["id"]): pid for pid, p in people.items() for s in p["sources"]}
        by_key: dict[str, set[str]] = {}
        for pid, p in people.items():
            for k in _keys(p):
                by_key.setdefault(k, set()).add(pid)
        removed = {tuple(x) for x in store.read_json(_dir() / "removed.json", [])}
        known = {(i["source"], i["ref"]) for i in interactions() if i.get("ref")}
        cleaned = []
        for rec in records:
            f = _clean(rec)
            basis = f.get("name", "") + "|" + "|".join(sorted(_keys(f)))
            cleaned.append((rec, f, str(rec.get("id") or "").strip() or "h:" + hashlib.sha1(basis.encode()).hexdigest()[:12]))
        listed, entries = {ext for _, _, ext in cleaned}, []
        for rec, f, ext in cleaned:
            if not f.get("name") or (source, ext) in removed:
                out["skipped"] += 1
                continue
            pid = by_src.get((source, ext))
            if not pid:
                near = {x for k in _keys(f) for x in by_key.get(k, ())}
                near = [x for x in near if _agree(people[x]["name"], f["name"]) and not any(
                    s["source"] == source and s["id"] in listed for s in people[x]["sources"])]
                pid = near[0] if len(near) == 1 else None
            p = json.loads(json.dumps(people[pid])) if pid else _new()
            before = json.dumps(p, sort_keys=True)
            prev = next((s["fields"] for s in p["sources"] if (s["source"], s["id"]) == (source, ext)), {})
            for k in FACTS:
                v = f.get(k, "")
                if v and k not in p["own"] and (not p[k] or (prev.get(k) and prev[k] != v)):
                    _set(p, k, v, source)
            for k in LISTS:
                p[k] = _union(k, p[k], f.get(k, []))
            p["sources"] = [s for s in p["sources"] if (s["source"], s["id"]) != (source, ext)] + [
                {"source": source, "id": ext, "fields": {k: f[k] for k in FACTS if f.get(k)}}]
            if json.dumps(p, sort_keys=True) != before:
                _save(p)
                out["updated" if pid else "added"] += 1
                people[p["id"]] = p
                by_src[(source, ext)] = p["id"]
                for k in _keys(p):
                    by_key.setdefault(k, set()).add(p["id"])
            else:
                out["same"] += 1
            for i in rec.get("interactions") or []:
                if i.get("summary") and (source, i.get("ref") or "") not in known:
                    known.add((source, i.get("ref") or ""))
                    entries.append(_entry([p["id"]], i["summary"], i.get("date", ""), i.get("channel", ""), "", "", source, i.get("ref") or ""))
        _append(entries)
    store.commit("zero", f"People from {source}: {out['added']} added, {out['updated']} updated")
    return out


def _unescape(v: str) -> str:
    return re.sub(r"\\([,;:\\nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v).strip()


def parse_vcards(text: str) -> list[dict]:
    """People from vCard text: one record per card that names a person. Company cards are left out."""
    out = []
    for block in re.findall(r"BEGIN:VCARD(.*?)END:VCARD", text, re.S | re.I):
        rec: dict = {"emails": [], "phones": [], "links": []}
        fn = n = org = uid = abuid = ""
        company = False
        for line in re.sub(r"\r?\n[ \t]", "", block).splitlines():  # a folded line continues on the next
            head, sep, value = line.partition(":")
            if not sep:
                continue
            name, *params = head.split(";")
            name = name.rsplit(".", 1)[-1].upper()  # item1.EMAIL
            parts = [_unescape(x) for x in re.split(r"(?<!\\);", value)] + [""] * 4
            if name == "FN":
                fn = _unescape(value)
            elif name == "N":
                n = " ".join(x for x in (parts[1], parts[2], parts[0]) if x)
            elif name == "ORG":
                org = parts[0]
            elif name == "TITLE":
                rec["role"] = _unescape(value)
            elif name == "EMAIL":
                rec["emails"].append(_unescape(value))
            elif name == "TEL":
                rec["phones"].append(_unescape(value))
            elif name in ("URL", "X-SOCIALPROFILE"):
                rec["links"].append(_unescape(value))
            elif name == "ADR":
                rec.setdefault("city", parts[3])
            elif name == "NOTE":
                rec["notes"] = _unescape(value)
            elif name == "BDAY":
                m = re.match(r"(\d{4}|--)-?(\d{2})-?(\d{2})", value.strip())
                no_year = m and (m.group(1) == "--" or any(x.upper().startswith("X-APPLE-OMIT-YEAR") for x in params))
                rec["birthday"] = f"{'-' if no_year else m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
            elif name == "UID":
                uid = value.strip()
            elif name == "X-ABUID":
                abuid = value.strip()
            elif name == "X-ABSHOWAS":
                company = value.strip().upper() == "COMPANY"
        rec.update(name="" if company else fn or n, company=org, id=abuid or uid)
        out.append(rec)
    return out


def parse_linkedin(text: str) -> list[dict]:
    """People from LinkedIn's own export, Connections.csv. The file starts with a few lines of notes."""
    start = re.search(r'^"?First Name"?,', text, re.M | re.I)
    if not start:
        raise ValueError("This is not LinkedIn's Connections.csv: it has no First Name column.")
    out = []
    for row in csv.DictReader(io.StringIO(text[start.start():])):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        name, url = f"{row.get('first name', '')} {row.get('last name', '')}".strip(), row.get("url", "")
        rec = {"id": _url(url), "name": name, "links": [url] if url else [], "company": row.get("company", ""),
               "role": row.get("position", ""), "emails": [row["email address"]] if row.get("email address") else []}
        for fmt in ("%d %b %Y", "%Y-%m-%d", "%m/%d/%y"):
            try:
                when = datetime.strptime(row.get("connected on", ""), fmt).date().isoformat()
            except ValueError:
                continue
            rec["interactions"] = [{"date": when, "channel": "linkedin", "summary": "Connected on LinkedIn",
                                    "ref": "connected " + (rec["id"] or name)}]
            break
        out.append(rec)
    return out


def read_file(name: str, data: bytes) -> tuple[str, list[dict]]:
    """The source and records of a dropped file: a vCard file, or LinkedIn's Connections.csv."""
    text = data.decode("utf-8-sig", "replace")
    if "BEGIN:VCARD" in text.upper():
        return "vcard", parse_vcards(text)
    if name.lower().endswith(".csv"):
        return "linkedin", parse_linkedin(text)
    raise ValueError("Swim reads vCard files (.vcf) and LinkedIn's Connections.csv.")


def mac_contacts() -> list[dict]:
    """Every card of this Mac's Contacts, asked for as vCards. macOS asks the owner once to allow it."""
    if sys.platform != "darwin":
        raise ValueError("Contacts can only be read on a Mac: export them as a vCard file there and import the file.")
    script = ['tell application "Contacts" to set cards to vcard of every person',
              "set AppleScript's text item delimiters to linefeed", "return cards as text"]
    try:
        run = subprocess.run(["osascript", *(x for s in script for x in ("-e", s))], capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        raise ValueError("Contacts did not answer. If macOS is asking for permission, answer it and try again.")
    if run.returncode:
        why = (run.stderr.strip().splitlines() or ["no answer"])[-1]
        raise ValueError(f"Could not read Contacts: {why} Allow it in System Settings, Privacy & Security, Automation.")
    return parse_vcards(run.stdout)
