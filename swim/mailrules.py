"""Mail rules: the IN filters of each workspace, listed together in Zero's Preferences → Mail & calls.

A rule (records type `filter`, mail.py) lets a workspace take the mail it catches with no model: the owner writes
them. Zero once learned one from each placement its step made (made by "Zero", `MAKER`); that made a rule per cold
sender, each catching one mail, and is gone: Zero now reads each new mail once, by the mail manifest (mailread.py).
The rules it made are deleted once (`purge`, as Swim starts).

Every rule of every workspace is listed (`every`), where the owner edits one (tested on the mail Swim holds and
refused with why, `edit`), turns it off, removes it, or sees what it catches (`caught`; web/mailrules.js).

Mail only (Gmail, Outlook): a chat channel's account (routing.web: LinkedIn, WhatsApp) has no rules.
"""
from __future__ import annotations

from . import records, routing, store

MAKER = "Zero"  # who the rules Zero made by itself were made by, in their `created`
BROAD = 10  # conversations held before a rule may be called too broad


# ------------------------------------------------------------------ what a workspace reads

def purge() -> int:
    """Delete the rules Zero made by itself (`MAKER`), once: they were learned from one mail each. Returns how many."""
    gone = 0
    for w in store.workspaces():
        for r in records.find(w["id"], "filter"):
            if (r.get("created") or {}).get("by") == MAKER and not r["fields"].get("out"):
                try:
                    records.remove(w["id"], "filter", r["id"], by="you")
                    gone += 1
                except (KeyError, records.Refused):
                    continue
    return gone


def accounts(wid: str) -> list[str]:
    """The mailboxes a workspace reads: never a chat channel."""
    from . import mail
    return [a for a in mail.boxes(store.workspace(wid)) if not routing.web(a)]


def conversations(wid: str) -> list[tuple[str, str, list[dict]]]:
    """Every conversation of the workspace's mailboxes, as Swim holds them: (account, id, messages)."""
    from . import mail
    out = []
    for acc in accounts(wid):
        for cid, ms in mail.held(acc)["conversations"].items():
            out.append((acc, cid, ms))
    return out


def _in(wid: str) -> list[dict]:
    return [r for r in records.find(wid, "filter") if not r["fields"].get("out")]


def catches(f: dict, ms: list[dict]) -> bool:
    from . import mail
    return any(mail.fits(f, m) for m in ms)


def _names() -> dict[str, str]:
    return {w["id"]: w.get("name") or w["id"] for w in store.workspaces()}


# ------------------------------------------------------------------ the test

def test(wid: str, rule: dict, origin: list[tuple[str, str]] = (), convs: list | None = None) -> dict:
    """Try a rule of workspace `wid` on the mail Swim holds. `ok` says whether it may be kept, `why` why not, `caught`
    how many conversations it catches. `origin`, (account, conversation) pairs, are what it must catch."""
    from . import mail
    try:
        f = records._fit(wid, "filter", {"title": rule.get("title") or "Rule", "match": rule.get("match") or "all",
                                         "conditions": rule.get("conditions") or [], "why": rule.get("why") or ""})
    except records.Refused as exc:
        return {"ok": False, "why": f"the rule does not fit: {exc}", "caught": 0}
    convs = conversations(wid) if convs is None else convs
    by = {(acc, cid): ms for acc, cid, ms in convs}
    for k in origin:
        ms = by.get(tuple(k))
        if ms is None or not catches(f, ms):
            subject = ms[-1]["subject"] if ms else k[1]
            return {"ok": False, "why": f"it does not catch the conversation it is made for: {subject!r}", "caught": 0}
    placed = {acc: routing.load(acc)["placed"] for acc in {acc for acc, _, _ in convs}}
    down = {k for k, v in mail._triage(wid)["decided"].items() if v in ("skip", "spam")}
    names, caught = _names(), 0
    for acc, cid, ms in convs:
        if not catches(f, ms):
            continue
        caught += 1
        p = placed[acc].get(cid)
        if p and wid not in p["to"]:
            who = "the owner" if p.get("by") == "you" else "the sort"
            where = ", ".join(names.get(w, w) for w in p["to"]) or "no workspace but Zero"
            return {"ok": False, "why": f"it catches {ms[-1]['subject']!r}, which {who} placed in {where}", "caught": caught}
        if any(m["key"] in down for m in ms):
            return {"ok": False, "why": f"it catches mail the owner said does not belong here: {ms[-1]['subject']!r}", "caught": caught}
    if len(convs) >= BROAD and caught > len(convs) / 2:
        return {"ok": False, "why": f"too broad: it catches {caught} of the {len(convs)} conversations held", "caught": caught}
    return {"ok": True, "why": "", "caught": caught}


# ------------------------------------------------------------------ what the owner sees

def _line(r: dict, names: dict, convs: list) -> dict:
    f = r["fields"]
    return {"wid": r["workspace"], "workspace": names.get(r["workspace"], r["workspace"]), "id": r["id"],
            "title": f["title"], "match": f["match"], "conditions": f["conditions"], "why": f["why"], "on": f["on"],
            "by": r["created"]["by"], "at": r["created"]["at"], "zero": r["created"]["by"] == MAKER,
            "caught": sum(1 for _, _, ms in convs if catches(f, ms))}


def caught(wid: str, rid: str) -> list[dict]:
    """The conversations a rule catches, newest first: each with its key (the conversation page's address in the
    workspace), its subject, and its messages (who, when, a snippet), so the owner sees at a glance what the rule lets in."""
    from . import mail
    f = records.get(wid, "filter", rid)["fields"]
    out = []
    for acc, cid, ms in conversations(wid):
        if not catches(f, ms):
            continue
        out.append({"key": mail.key(acc, cid), "subject": ms[-1]["subject"] or "(no subject)", "date": ms[-1]["date"],
                    "messages": [{"from": m["from"]["name"] or m["from"]["address"], "address": m["from"]["address"],
                                  "date": m["date"], "snippet": m.get("snippet", ""), "hit": mail.fits(f, m)} for m in ms]})
    return sorted(out, key=lambda c: c["date"], reverse=True)


def every() -> list[dict]:
    """Every IN rule of every workspace, newest first, each with how many conversations it catches."""
    names, out = _names(), []
    for w in names:
        rules = _in(w)
        if not rules:
            continue
        convs = conversations(w)
        out += [_line(r, names, convs) for r in rules]
    return sorted(out, key=lambda x: x["at"], reverse=True)


def edit(wid: str, rid: str, changes: dict) -> dict:
    """The owner's edit of a rule (its title, match, conditions, why) or its switch (`on`). New conditions are tested
    on the mail Swim holds: refused with why when they fail."""
    r = records.get(wid, "filter", rid)
    if r["fields"].get("out"):
        raise ValueError("Zero's OUT filters are edited where they are made")
    keep = {k: changes[k] for k in ("title", "match", "conditions", "why", "on") if k in changes}
    if "conditions" in keep:
        keep["conditions"] = [{"field": c.get("field"), "op": c.get("op") or "is", "value": (c.get("value") or "").strip()}
                              for c in keep["conditions"] if (c.get("value") or "").strip()]
    rule = {**r["fields"], **keep}
    if any(k in keep for k in ("match", "conditions")) or keep.get("on") and not r["fields"]["on"]:
        tried = test(wid, rule)
        if not tried["ok"]:
            raise ValueError(f"Not saved: {tried['why']}.")
    records.update(wid, "filter", rid, keep, by="you")
    return _line(records.get(wid, "filter", rid), _names(), conversations(wid))


def remove(wid: str, rid: str) -> None:
    r = records.get(wid, "filter", rid)
    if r["fields"].get("out"):
        raise ValueError("Zero's OUT filters are removed where they are listed")
    records.remove(wid, "filter", rid, by="you")
