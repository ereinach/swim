"""Renaming a workspace's slug, its id: in its addresses, its threads, its records, and in what Zero keeps about it.

The owner asks for it in the workspace's Danger zone; the new slug waits in config.json (`rename` on the workspace's
entry) and is applied when Swim starts, before any routine runs or any page asks for anything, so nothing reads or
writes while the files are rewritten. An agent's run survives a restart and carries the old slug in its badge, so a
rename waits for the next start while one of the workspace's threads is running.

What holds the slug: the entry in config.json and workspace.json; each thread (`workspace`) and record (`workspace`)
and terminal; in Zero, the threads it started there (`started`), the people linked to it (`workspaces`), the
interactions logged in it (and their pointers, `cite`), the owner's screen time and guardian snoozes, by day; and the
pointers into it in every knowledge base (sources.py). Standard library only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import sources, store

SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def ask(wid: str, new: str) -> str:
    """Queue a new slug for a workspace, applied at the next start. "" or the current slug cancels it."""
    if wid == "zero":
        raise ValueError("Zero keeps its slug")
    new = (new or "").strip()
    with store.lock:
        cfg = store._load_config()
        entry = next((e for e in cfg["workspaces"] if e["id"] == wid), None)
        if entry is None:
            raise KeyError(wid)
        if new in ("", wid):
            entry.pop("rename", None)
        else:
            if not SLUG.fullmatch(new):
                raise ValueError("a slug is lowercase letters and digits, with dashes between words, like my-project")
            taken = {e["id"] for e in cfg["workspaces"]} | {e.get("rename") for e in cfg["workspaces"] if e is not entry}
            if new in taken or new == "zero":
                raise ValueError(f"the slug {new} is taken")
            entry["rename"] = new
        store.write_json(store._config_path(), cfg)
    return new if new != wid else ""


def _rewrite(path, change) -> None:
    """Read a JSON file, let `change` edit it in place, and write it back if it said it changed something."""
    data = store.read_json(path)
    if data is not None and change(data):
        store.write_json(path, data)


def _move(old: str, new: str) -> None:
    sd = store.state_dir(old)

    def field(d):  # everything in its folder is its own: a field left on another slug (reunite) is brought along too
        if d.get("workspace") not in (None, new):
            d["workspace"] = new
            for k in ("source", "receipt"):  # the pointers the books keep on an invoice, a payment, a filing
                if isinstance((d.get("fields") or {}).get(k), str):
                    d["fields"][k] = sources.renamed(d["fields"][k], old, new)
            refs(d.get("fields") or {})
            return True

    def refs(d):  # the links a record or a person holds (links.py)
        was = d.get("refs") or []
        now = [{**x, "href": sources.renamed(x.get("href", ""), old, new)} for x in was]
        if now != was:
            d["refs"] = now
            return True

    _rewrite(sd / "workspace.json", lambda d: d.update(id=new) or True)
    for w in store.workspaces():  # its projects name it (`under`): they follow
        if w.get("under") == old:
            _rewrite(Path(w["path"]) / ".swim" / "workspace.json", lambda d: d.update(under=new) or True)
    for w in store.workspaces():  # the links each one keeps name things by their workspace: made again (links.py)
        (store.state_dir(w["id"]) / "runs" / "links.json").unlink(missing_ok=True)
    from . import links
    links._CACHE.clear()
    for pattern in ("threads/*.json", "records/*/*.json", "runs/terminals/*.json"):
        for p in sd.glob(pattern):
            _rewrite(p, field)

    zero = store.state_dir("zero")

    def started(t):
        links = [s for s in t.get("started") or [] if s.get("workspace") == old]
        for s in links:
            s["workspace"] = new
        return bool(links)

    def linked(p):
        moved = bool(refs(p))
        if old in p.get("workspaces", []):
            p["workspaces"] = [new if w == old else w for w in p["workspaces"]]
            return True
        return moved

    def by_day(d):
        if old in d:
            d[new] = d.pop(old)
            return True

    for p in (zero / "threads").glob("*.json"):
        _rewrite(p, started)
    for p in (zero / "people").glob("p-*.json"):
        _rewrite(p, linked)
    if sd != zero:
        for p in (zero / "records").glob("*/*.json"):  # Zero's records may link into any workspace
            _rewrite(p, lambda d: refs(d.get("fields") or {}))
    for p in (zero / "people" / "interactions").glob("*.jsonl"):
        rows = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        cites = lambda r: [sources.renamed(c, old, new) for c in r.get("cite") or []]
        if any(r.get("workspace") == old or cites(r) != (r.get("cite") or []) for r in rows):
            rows = [{**r, "cite": cites(r)} if r.get("cite") else r for r in rows]
            p.write_text("".join(json.dumps({**r, "workspace": new} if r.get("workspace") == old else r,
                                            ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    for ws in store.workspaces():  # pointers into it, in every knowledge base (sources.py)
        wsd = sd if ws["id"] == old else store.state_dir(ws["id"])
        for p in (wsd / "knowledge").rglob("*.md"):
            text = p.read_text(encoding="utf-8")
            if sources.renamed(text, old, new) != text:
                p.write_text(sources.renamed(text, old, new), encoding="utf-8")
    for p in [*(zero / "screen").glob("*.json"), *(zero / "guardian").glob("*.json")]:
        _rewrite(p, by_day)

    def homes(d):  # the accounts connected from it, and the sign-ins it started (composio.py)
        mine = [k for k, w in (d.get("homes") or {}).items() if w == old]
        claims = [c for c in d.get("claims") or [] if c.get("home") == old]
        for k in mine:
            d["homes"][k] = new
        for c in claims:
            c["home"] = new
        return bool(mine or claims)

    _rewrite(store.home() / "accounts.json", homes)


def reunite(cfg: dict) -> bool:
    """A workspace whose folder was moved, then added again from its new place, got a second slug (`app-2`) while its
    threads and records still name the first. Its old entry, now pointing at nothing, is dropped, and the new one is
    renamed back to the slug its threads hold. True when config changed."""
    changed = False
    for gone in list(cfg["workspaces"]):
        if gone["id"] == "zero" or (Path(gone["path"]) / ".swim" / "workspace.json").exists():
            continue
        for entry in cfg["workspaces"]:
            if entry is gone or entry["id"] == "zero" or entry.get("rename"):
                continue
            threads = [store.read_json(p) or {} for p in (Path(entry["path"]) / ".swim" / "threads").glob("*.json")]
            named = [t.get("workspace") for t in threads]
            if any(t.get("run") for t in threads):  # while one runs, at the next start (as a rename waits)
                continue
            if gone["id"] in named:  # its threads were made under the slug whose folder is gone
                cfg["workspaces"].remove(gone)
                entry["rename"] = gone["id"]
                changed = True
                break
    return changed


def apply() -> list[str]:
    """Apply the slugs waiting in config.json. Returns why a rename still waits, one line each."""
    waits = []
    with store.lock:
        cfg = store._load_config()
        if reunite(cfg):
            store.write_json(store._config_path(), cfg)
        for entry in cfg["workspaces"]:
            old, new = entry["id"], entry.get("rename")
            if not new:
                continue
            if any(t.get("run") for t in store.list_threads(old)):
                waits.append(f"{old} → {new}: a thread is running; it is renamed at the next start")
                continue
            _move(old, new)
            entry["id"] = new
            del entry["rename"]
            store.write_json(store._config_path(), cfg)  # after each one, so a crash leaves no half-renamed entry
            store.commit(new, f"Rename the workspace's slug: {old} → {new}")
            store.commit("zero", f"Follow a workspace renamed {old} → {new}")
    return waits
