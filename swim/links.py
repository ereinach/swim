"""Links: every Swim thing has an address, and one lookup says what it links to and what links to it.

The grammar, the link types and how they map to the standards are written once, in docs/LINKS.md. In short:

    swim:call/<thread id of Zero>[#n-m]        a recorded call, or turns n to m of it
    swim:thread/<ws>/<thread id>[#n-m]         a thread, or messages n to m of it
    swim:mail/<ws>/<conversation key>[#n]      a mail conversation (the key %-encoded)
    swim:doc/<ws>/<path>[#n-m]                 a file of the knowledge base, or uploads/<id>
    swim:person/<p-id>                         someone in People (kept once, in Zero)
    swim:interaction/<i-id>                    an entry of a person's timeline
    swim:<record type>/<ws>/<record id>        a task, an event, an invoice… (records.TYPES)
    https://…                                  a page on the web, by its own address

A link is (subject, rel, href), in the shape of RFC 8288's web links. Almost every link is already written in a field
(a task's `parent`, `origin`, `people`; a payment's `invoice`; an interaction's `cite`; an index page's lines), and is
read from there. What no field holds goes in `refs`, a list on every record and on a person:
{href, rel, title, at, by}. Nothing is written twice: the lookup works the reverse out from the files.

The index is per file: each file's links, kept with its stat in the workspace's `runs/links.json` (out of git), and read
again only when the file changed. No model, no embeddings: search finds a thing, links make the next hop exact.
Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import quote, unquote

from . import store

# rel -> its name read from the other end. The first four are what an agent or the owner writes in `refs`; the rest
# are read from fields (FIELDS), and a ref that would repeat one is refused.
RELS = {"source": "source-of", "about": "subject-of", "mentions": "mentioned-in", "related": "related",
        "with": "took-part", "part-of": "has-part", "worked-in": "works-on", "waits-on": "unblocks",
        "settles": "settled-by", "tracked-by": "tracks"}
WRITABLE = ("source", "about", "mentions", "related")
FIELDS = {"parent": "part-of", "series": "part-of", "blocked_by": "waits-on", "thread": "worked-in", "origin": "source",
          "task": "tracked-by", "invoice": "settles", "filing": "settles"}  # a record's link fields (records.Link)
POINTERS = ("source", "receipt")  # a record's fields that hold a pointer as text (the books)
PASSAGES = ("call", "thread", "mail", "doc")  # sources.py's kinds: a fragment names a passage
LONE = ("call", "person", "interaction")  # kinds whose address names no workspace
BARE = re.compile(r"(?:swim|swarmy):[a-z]+/[^\s)\]>\"'`,;]+")  # legacy-name: a Swim address in a text
MOST = 100


class Unknown(ValueError):
    """Not an address Swim reads, or one this workspace may not see. The message says why."""


def _kinds() -> tuple[str, ...]:
    from . import records
    return (*PASSAGES, "person", "interaction", *records.TYPES)


def parse(u: str) -> dict:
    """{"kind", "ws", "id", "part", "base"}: the thing an address names, and `base`, the address without its passage."""
    u = (u or "").strip()
    if re.match(r"https?://\S+$", u):
        return {"kind": "web", "ws": "", "id": u, "part": "", "base": u.split("#", 1)[0]}
    m = re.fullmatch(r"(?:swim|swarmy):([a-z]+)/([^#\s]+)(?:#(\S*))?", u)  # legacy-name
    if not m or m[1] not in _kinds():
        raise Unknown(f"not a Swim address: {u!r} (see docs/LINKS.md)")
    kind, path, part = m[1], m[2], m[3] or ""
    if part and (kind not in PASSAGES or not re.fullmatch(r"\d+(?:-\d+)?", part)):
        raise Unknown(f"{u!r}: only a call, a thread, a mail or a document has parts, written #n or #n-m")
    if kind in LONE:
        ws, rid = ("zero" if kind == "call" else ""), path
        if "/" in rid:
            raise Unknown(f"{u!r}: a {kind} is named swim:{kind}/<id>")
    else:
        ws, _, rid = path.partition("/")
        if not rid:
            raise Unknown(f"{u!r}: a {kind} is named swim:{kind}/<workspace>/<id>")
        if kind == "mail":
            rid = unquote(rid)
        elif kind != "doc" and "/" in rid:
            raise Unknown(f"{u!r}: a {kind} is named swim:{kind}/<workspace>/<id>")
    base = "swim:" + u.split(":", 1)[1].split("#", 1)[0]
    return {"kind": kind, "ws": ws, "id": rid, "part": part, "base": base}


def norm(u: str) -> str:
    """The address as Swim writes it (the old scheme read as the new one)."""
    p = parse(u)
    return p["base"] + (f"#{p['part']}" if p["part"] else "") if p["kind"] != "web" else u.strip()


def uri(kind: str, *path: str, part: str = "") -> str:
    """An address: `uri("task", "shop", "t-1")`, `uri("person", "p-1a2b3c4d")`, `uri("call", tid, part="2-3")`."""
    return f"swim:{kind}/" + "/".join(quote(p, safe="/-_.") if kind == "mail" else p for p in path) + (f"#{part}" if part else "")


def base(u: str) -> str:
    try:
        return parse(u)["base"]
    except Unknown:
        return u


def mentioned(text: str) -> list[str]:
    """The Swim addresses a text names, bare or in markdown links, each once, as Swim writes them."""
    out = []
    for m in BARE.findall(text or ""):
        try:
            out.append(norm(m.rstrip(".:!?")))
        except Unknown:
            continue
    return list(dict.fromkeys(out))


# ------------------------------------------------------------------- refs, checked by the gate

def _exists(n: dict) -> bool:
    from . import people, records
    try:
        if n["kind"] == "person":
            people.get(n["id"])
        elif n["kind"] in ("call", "thread"):
            store.get_thread(n["ws"], n["id"])
        elif n["kind"] in records.TYPES:
            records.get(n["ws"], n["kind"], n["id"])
        return True
    except (KeyError, ValueError):
        return False


def check_refs(wid: str, refs, me: str = "", fields: list[tuple[str, str]] | None = None, by: str = "",
               kept: set | None = None) -> list[dict]:
    """The refs as they are kept, or Unknown with why. `me` is the address of what holds them (no link to itself);
    `fields` the (rel, href) its fields already say (a ref that repeats one is dropped); `by` who adds the new ones;
    `kept` the addresses it held already, not asked for again (what one points to may have gone since: Noctambulist says so)."""
    if refs is None:
        return []
    if not isinstance(refs, list):
        raise Unknown("refs: a list of links {href, rel, title}")
    said, out = set(fields or []), {}
    for x in refs:
        if isinstance(x, str):
            x = {"href": x, "rel": "related"}
        if not isinstance(x, dict) or not x.get("href"):
            raise Unknown("refs: each link has an href")
        rel = x.get("rel") or "related"
        if rel not in WRITABLE:
            raise Unknown(f"refs: rel {rel!r} is not one written by hand (" + ", ".join(WRITABLE) + "; "
                          + ("it comes from a field" if rel in RELS else "see docs/LINKS.md") + ")")
        href = norm(str(x["href"]))
        n = parse(href)
        if me and n["base"] == base(me):
            raise Unknown("refs: a thing does not link to itself")
        if wid != "zero" and n["kind"] not in ("web", *LONE) and n["ws"] != wid:
            raise Unknown(f"refs: {href} is not this workspace's (a ref points into this workspace, to a call, a person or the web)")
        if n["kind"] not in ("web", "mail", "doc") and href not in (kept or ()) and not _exists(n):
            raise Unknown(f"refs: there is no {n['kind']} {n['id']!r}")
        if (rel, href) in said or (rel, href) in out:
            continue
        out[(rel, href)] = {"href": href, "rel": rel, "title": " ".join(str(x.get("title") or "").split())[:200],
                            "at": str(x.get("at") or store.now()), "by": str(x.get("by") or by)}
    return list(out.values())


# ------------------------------------------------------------------- what each file says

def _edge(s: str, st: str, rel: str, href: str, t: str = "", at: str = "", frm: str = "") -> dict:
    return {"s": s, "st": st, "rel": rel, "href": href, "t": t, "at": (at or "")[:10], "from": frm}


def _record_title(f: dict, kind: str, rid: str) -> str:
    return f.get("title") or f.get("label") or f.get("party") or (f"{f.get('regime')} {f.get('start')}" if kind == "filing" else "") or f"{kind} {rid}"


def record_edges(wid: str, r: dict) -> list[dict]:
    """What a record links to: its link fields, the people it is about, its pointers, the addresses in its note, its refs."""
    from . import records
    kind, f = r["type"], r["fields"]
    me, title, at = uri(kind, wid, r["id"]), _record_title(f, kind, r["id"]), (r.get("updated") or r.get("created") or {}).get("at", "")
    out = []
    for name, info in records.TYPES[kind].model_fields.items():
        to = (info.json_schema_extra or {}).get("link") if isinstance(info.json_schema_extra, dict) else None
        if to and name in FIELDS:
            v = f.get(name)
            for one in (v if isinstance(v, list) else [v] if v else []):
                out.append(_edge(me, title, FIELDS[name], uri(to, wid, one), at=at, frm=name))
    for pid in f.get("people") or []:
        out.append(_edge(me, title, "about", uri("person", pid), at=at, frm="people"))
    for name in POINTERS:
        v = f.get(name)
        if isinstance(v, str) and v.strip():
            try:
                out.append(_edge(me, title, "source", norm(v), at=at, frm=name))
            except Unknown:
                pass
    for h in mentioned(f.get("note") if isinstance(f.get("note"), str) else ""):
        out.append(_edge(me, title, "mentions", h, at=at, frm="note"))
    for x in f.get("refs") or []:
        out.append(_edge(me, title, x["rel"], x["href"], x.get("title", ""), x.get("at") or at, "refs"))
    return out


def field_links(wid: str, kind: str, rid: str, f: dict) -> list[tuple[str, str]]:
    """The (rel, href) a record's fields say, not its refs: what a ref may not repeat."""
    return [(e["rel"], e["href"]) for e in record_edges(wid, {"type": kind, "id": rid, "fields": {**f, "refs": []}})]


def _person_edges(p: dict) -> list[dict]:
    me, out = uri("person", p["id"]), []
    for r in p.get("relations") or []:
        out.append(_edge(me, p["name"], "related", uri("person", r["to"]), r.get("kind", ""), p.get("updated", ""), "relations"))
    for x in p.get("refs") or []:
        out.append(_edge(me, p["name"], x["rel"], x["href"], x.get("title", ""), x.get("at", ""), "refs"))
    return out


def _interaction_edges(rows: list[dict]) -> list[dict]:
    """Each interaction: the source it happened in (its pointers, else its thread) `with` each person in it."""
    out = []
    for i in rows:
        where = list(i.get("cite") or [])
        if not where and i.get("workspace") and i.get("thread"):
            where = [uri("thread", i["workspace"], i["thread"])]
        for c in where:
            try:
                c = norm(c)
            except Unknown:
                continue
            for pid in i.get("people") or []:
                out.append(_edge(c, i.get("summary", ""), "with", uri("person", pid), at=i.get("date", ""), frm="interaction"))
    return out


def _thread_payload(wid: str, t: dict) -> dict:
    """A thread's own links (the thread of Zero it was started from), and whether it is a recorded call and where it went."""
    me, out = uri("thread", wid, t["id"]), []
    if t.get("origin"):
        out.append(_edge(me, t.get("title", ""), "source", uri("thread", "zero", t["origin"]), at=t.get("created", ""), frm="origin"))
    first = (t.get("messages") or [{}])[0]
    call = first.get("call") if wid == "zero" else None
    return {"edges": out, "call": {"title": call.get("title") or t.get("title", ""), "date": call.get("date") or t.get("created", "")[:10],
                                   "to": [s.get("workspace") for s in t.get("started") or []]} if call else None}


LINE_DATE = re.compile(r"^\s*-\s*(\d{4}-\d{2}-\d{2})")


def _doc_edges(wid: str, name: str, text: str) -> list[dict]:
    """An index page: each passage it points to is `about` its subject. Any other document `mentions` what it points to."""
    me = uri("doc", wid, name)
    if name.startswith("index/"):
        out = []
        for line in text.splitlines():
            for h in mentioned(line):
                d = LINE_DATE.match(line)
                said = re.sub(r"\s*→?\s*\[[^\]]*\]\([^)]*\)", "", line).strip(" -·")
                out.append(_edge(h, said[:160], "about", me, name, d[1] if d else "", "index"))
        return out
    return [_edge(me, name, "mentions", h, frm="text") for h in mentioned(text)]


# ------------------------------------------------------------------- the index, file by file

_LOCK = threading.RLock()
_CACHE: dict[str, dict] = {}  # workspace -> {path: [stamp, payload]}, as kept in its runs/links.json
_DIRTY: set[str] = set()


def _kept(wid: str) -> dict:
    if wid not in _CACHE:
        try:
            _CACHE[wid] = json.loads((store.state_dir(wid) / "runs" / "links.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            _CACHE[wid] = {}
    return _CACHE[wid]


def _save(wid: str) -> None:
    """Out of git, and quietly: no page is told (a lookup is a read, and a page refreshes on what it is told)."""
    p = store.state_dir(wid) / "runs" / "links.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(_CACHE[wid], ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def _read(p: Path, kind: str):
    text = p.read_text(encoding="utf-8")
    if kind == "jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return text if kind == "text" else json.loads(text)


def _files(wid: str):
    """(path, how to read it, what to make of it) for every file a workspace's links are read from."""
    from . import records
    sd = store.state_dir(wid)
    for kind in records.TYPES:
        for p in (sd / "records" / kind).glob("*.json"):
            yield p, "json", lambda r, wid=wid: {"edges": record_edges(wid, records._whole(r))}
    for p in (sd / "threads").glob("*.json"):
        yield p, "json", lambda t, wid=wid: _thread_payload(wid, t)
    kb = sd / "knowledge"
    for p in kb.rglob("*.md"):
        name = p.relative_to(kb).as_posix()
        if not any(part.startswith(".") for part in p.relative_to(kb).parts):
            yield p, "text", lambda text, wid=wid, name=name: {"edges": _doc_edges(wid, name, text)}
    if wid == "zero":
        for p in (sd / "people").glob("p-*.json"):
            yield p, "json", lambda x: {"edges": _person_edges(x)}
        for p in (sd / "people" / "interactions").glob("*.jsonl"):
            yield p, "jsonl", lambda rows: {"edges": _interaction_edges(rows)}


def _payloads(wid: str) -> list[tuple[str, dict]]:
    """What each of the workspace's files says, read again only for the files that changed since."""
    with _LOCK:
        kept, seen, now = _kept(wid), set(), time.time_ns()
        out = []
        for p, how, make in _files(wid):
            key = str(p)
            try:
                st = os.stat(key)
            except FileNotFoundError:
                continue
            stamp = [st.st_mtime_ns, st.st_size, st.st_ino]
            seen.add(key)
            hit = kept.get(key)
            if hit and hit[0] == stamp:
                out.append((key, hit[1]))
                continue
            try:
                payload = make(_read(p, how))
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                continue  # a file being written, or not what it should be: read at the next lookup
            if now - st.st_mtime_ns > store.RACY:  # as read_json: not kept when just written
                kept[key] = [stamp, payload]
                _DIRTY.add(wid)
            out.append((key, payload))
        for key in [k for k in kept if k not in seen]:
            del kept[key]
            _DIRTY.add(wid)
        if wid in _DIRTY:
            _DIRTY.discard(wid)
            _save(wid)
        return out


def _graph(wid: str) -> tuple[list[dict], dict[str, dict]]:
    """Every link a workspace's lookup reads (Zero reads every workspace's, another its own and Zero's, filtered by
    `_visible`), and the recorded calls by their thread id in Zero, with the workspaces each was sent to."""
    wids = [w["id"] for w in store.workspaces()] if wid == "zero" else [wid, "zero"]
    edges, calls = [], {}
    for w in dict.fromkeys(wids):
        for key, x in _payloads(w):
            edges += x["edges"]
            if w == "zero" and x.get("call"):
                calls[Path(key).stem] = x["call"]
    return edges, calls


def _canon(u: str, calls: dict) -> str:
    """A thread of Zero that is a recorded call is named as the call."""
    m = re.fullmatch(r"swim:thread/zero/([^#/]+)(#.*)?", u)
    return f"swim:call/{m[1]}{m[2] or ''}" if m and m[1] in calls else u


def _visible(wid: str, u: str, calls: dict) -> bool:
    if wid == "zero":
        return True
    try:
        n = parse(u)
    except Unknown:
        return False
    if n["kind"] in ("web", "person", "interaction"):
        return True
    if n["kind"] == "call":
        return wid in (calls.get(n["id"]) or {}).get("to", [])
    return n["ws"] == wid


def describe(u: str, calls: dict | None = None) -> dict:
    """{"kind", "title", "at"} of a thing, from what Swim keeps: never what a source says."""
    from . import people, records
    n = parse(u)
    k, title, at = n["kind"], "", ""
    try:
        if k == "web":
            title = n["id"]
        elif k == "person":
            title = people.get(n["id"])["name"]
        elif k == "call":
            c = (calls or {}).get(n["id"])
            if c:
                title, at = f"Call: {c['title']}", c["date"]
            else:
                t = store.get_thread("zero", n["id"])
                title, at = t["title"], t["created"][:10]
        elif k == "thread":
            t = store.get_thread(n["ws"], n["id"])
            title, at = t["title"], t["created"][:10]
        elif k == "doc":
            title = n["id"]
        elif k == "mail":
            title = "Mail conversation"
        elif k == "interaction":
            i = next((x for x in people.interactions() if x["id"] == n["id"]), None)
            title, at = (i["summary"], i["date"]) if i else ("", "")
        else:
            r = records.get(n["ws"], k, n["id"])
            title, at = _record_title(r["fields"], k, n["id"]), r["created"]["at"][:10]
    except (KeyError, ValueError, FileNotFoundError):
        pass
    return {"kind": k, "title": title or n["base"], "at": at}


def _mail_with(wid: str, pid: str, most: int = 5) -> list[dict]:
    """A person's latest mail conversations this workspace reads, as links: the conversation `with` them."""
    from . import directory, mail, mailboxes, people
    try:
        p = people.get(pid)
        mine = set(mail._ticked(store.workspace(wid)))
        convs = [c for c in directory.conversations(p) if c["account"] in mine][:most]
    except Exception:  # no mail reached here: the rest of the lookup stands
        return []
    return [_edge(uri("mail", wid, mailboxes.key(c["account"], c["thread"])), c.get("subject") or "(no subject)",
                  "with", uri("person", pid), at=c.get("date", ""), frm="mail") for c in convs]


def lookup(wid: str, of: str, rel: str = "", way: str = "", limit: int = 20) -> dict:
    """What a thing links to (`out`) and what links to it (`in`), one hop, newest first: addresses, titles and dates,
    never content. `rel` keeps one type of link, `way` one direction ("out" or "in")."""
    edges, calls = _graph(wid)
    me = _canon(norm(of), calls)
    if not _visible(wid, me, calls):
        raise Unknown(f"{me} is not this workspace's")
    mine = base(me)
    n = parse(me)
    if n["kind"] == "person":
        edges = edges + _mail_with(wid, n["id"])
    out, inn = {}, {}
    for e in edges:
        s, h = _canon(e["s"], calls), _canon(e["href"], calls)
        if rel and e["rel"] != rel:
            continue
        if base(s) == mine and way != "in" and _visible(wid, h, calls) and base(h) != mine:
            item = {"rel": e["rel"], "href": h, "title": e["t"], "at": e["at"], "from": e["from"]}
            was = out.get((e["rel"], h))
            if not was or item["at"] > was["at"]:
                out[(e["rel"], h)] = item
        if base(h) == mine and way != "out" and _visible(wid, s, calls) and base(s) != mine:
            item = {"rel": e["rel"], "as": RELS[e["rel"]], "href": s, "title": e["st"], "at": e["at"], "from": e["from"],
                    **({"part": h.split("#", 1)[1]} if "#" in h and "#" not in me else {})}
            was = inn.get((e["rel"], s))
            if not was or item["at"] > was["at"]:
                inn[(e["rel"], s)] = item
    limit = max(1, min(int(limit or 20), MOST))

    def ranked(items: dict) -> list[dict]:
        got = sorted(items.values(), key=lambda x: x["at"] or "", reverse=True)[:limit]
        for x in got:
            if not x["title"] or x["from"] == "relations":
                d = describe(x["href"], calls)
                x["title"] = f"{d['title']} ({x['title']})" if x["from"] == "relations" and x["title"] else d["title"]
                x["at"] = x["at"] or d["at"]
        return got

    d = describe(me, calls)
    return {"of": me, "kind": d["kind"], "title": d["title"], "at": d["at"], "out": ranked(out), "in": ranked(inn),
            "more": {"out": max(0, len(out) - limit), "in": max(0, len(inn) - limit)}}


# ------------------------------------------------------------------- what leads nowhere

def broken(wid: str) -> list[tuple[str, str, str]]:
    """The refs of the workspace's records (and, in Zero, of People) that lead nowhere: (where, address, why)."""
    from . import people, records, sources
    out = []

    def test(where: str, href: str) -> None:
        n = parse(href)
        if n["kind"] == "web":
            return
        if n["kind"] in PASSAGES:
            try:
                sources.read(wid if wid != "zero" else "zero", href)
            except sources.Unknown as exc:
                out.append((where, href, str(exc)))
        elif not _exists(n):
            out.append((where, href, f"there is no {n['kind']} {n['id']}"))

    for kind in records.TYPES:
        for r in records.find(wid, kind):
            for x in r["fields"].get("refs") or []:
                test(f"{kind} {r['id']} ({_record_title(r['fields'], kind, r['id'])})", x["href"])
    if wid == "zero":
        for p in people.everyone():
            for x in p.get("refs") or []:
                test(f"person {p['id']} ({p['name']})", x["href"])
    return out
