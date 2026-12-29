"""Sent and Drafts: what the owner sent and the drafts they left, beside the Inbox's panels (web/mailfolders.js).

Nothing here runs by itself: the routine's fetch costs nothing more. A listing is asked of a mailbox only when the
owner opens the view, a page at a time (`PAGE` messages, one call per page and mailbox, without bodies), kept `KEEP`
seconds, one fetch at a time per account, and dropped when Swim saves, sends or discards a draft (`forget`). Each
service of mailboxes.SERVICES that has them gives `sent_page` and `drafts_page` (Gmail, Outlook); a web session has none.

A Sent row is a conversation the owner wrote in, its newest message they sent first; a Drafts row is one draft. In a
workspace that shares the account, a conversation Swim holds shows only where the Inbox would put it (mail.reason);
one it does not hold (no answer came) shows wherever the account is read. A conversation Swim holds none of opens
all the same: its page asks the mailbox for it (`thread`). Standard library only.
"""
from __future__ import annotations

import threading
import time

from . import composio, compose, mail, mailboxes, store

PAGE = 25  # messages asked of a mailbox in one call
KEEP = 120  # seconds a listing is kept: opened again meanwhile, it costs nothing
KINDS = ("sent", "drafts")

_KEPT: dict[tuple, dict] = {}  # (account, kind) -> {"at", "rows", "token", "done"}
_LOCKS: dict[str, threading.Lock] = {}
_WHERE: dict[str, tuple] = {}  # a conversation key listed -> (account, its mailbox's thread id)


def forget(account: str = "") -> None:
    """Drop what is kept (an account's, or all): a draft was saved, sent or discarded from Swim."""
    for k in [k for k in _KEPT if not account or k[0] == account]:
        _KEPT.pop(k, None)


def _lock(acc: str) -> threading.Lock:
    return _LOCKS.setdefault(acc, threading.Lock())


def _count(kind: str, rows: list[dict]) -> int:
    return len({mail._conv(m) for m in rows}) if kind == "sent" else len(rows)


def _listed(acc: str, app: str, kind: str, want: int) -> tuple[list[dict], bool]:
    """An account's listing, pages asked until it holds `want` rows or the mailbox has no more. Returns the rows and
    whether that is all of them."""
    with _lock(acc):
        hit = _KEPT.get((acc, kind))
        if not hit or time.monotonic() - hit["at"] > KEEP:
            hit = {"at": time.monotonic(), "rows": [], "token": "", "done": False}
        page = getattr(mail.SERVICES[app], f"{kind}_page")
        while _count(kind, hit["rows"]) < want and not hit["done"]:
            got, token = page(acc, PAGE, hit["token"])
            hit["rows"] += got
            hit["token"], hit["done"] = token, not token or not got
        _KEPT[(acc, kind)] = hit
        return hit["rows"], hit["done"]


def _boxes(wid: str, kind: str = "") -> dict[str, str]:
    """The mailboxes of the workspace that list Sent and Drafts: account -> service."""
    return {a: app for a, app in mail.boxes(store.workspace(wid)).items()
            if app in mail.EMAIL and hasattr(mail.SERVICES[app], f"{kind or 'sent'}_page")}


def _names(xs: list[dict]) -> list[str]:
    return [x.get("name") or x.get("address") or "" for x in xs or [] if x.get("name") or x.get("address")]


def listing(wid: str, kind: str, limit: int = PAGE) -> dict:
    """Sent or Drafts, newest first: `limit` rows at most, `more` when there are others, `errors` a mailbox gave."""
    if kind not in KINDS:
        raise KeyError(kind)
    limit = max(1, min(int(limit), 500))
    rows, more, errors = [], False, []
    for acc, app in _boxes(wid, kind).items():
        try:
            got, done = _listed(acc, app, kind, limit)
        except (composio.Error, mailboxes.Error) as exc:
            errors.append(f"{acc}: {exc}")
            continue
        rows += got
        more |= not done
    rows.sort(key=lambda m: m["date"], reverse=True)
    if kind == "sent":  # a conversation once, at its newest message the owner sent
        seen: set[str] = set()
        rows = [m for m in rows if not (mail._conv(m) in seen or seen.add(mail._conv(m)))]
    keys = {mail._conv(m) for m in rows}
    box = mail._box(wid)
    held: dict[str, list[dict]] = {}
    for m in box["messages"].values():
        if mail._conv(m) in keys:
            held.setdefault(mail._conv(m), []).append(m)
    ctx = mail._context(wid, box) if held else {}
    takes = {ck: any(mail.reason(m, ctx) for m in ms) for ck, ms in held.items()}  # a shared account: where the Inbox puts it
    out = []
    for m in rows:
        ck = mail._conv(m)
        if not takes.get(ck, True):
            continue
        _WHERE[ck] = (m["account"], m["thread"])
        row = {"key": ck, "account": m["account"], "app": m.get("app", ""), "to": _names(m.get("to")),
               "subject": m["subject"] or "(no subject)", "snippet": m["snippet"], "date": m["date"], "held": ck in held}
        if kind == "drafts":
            row |= {"mid": m["id"], "files": bool(m.get("attachments"))}
        out.append(row)
    shown = out[:limit]
    return {"kind": kind, "rows": shown, "more": more or len(out) > limit, "errors": errors, "mailboxes": len(_boxes(wid, kind))}


def thread(wid: str, ck: str) -> list[dict]:
    """A conversation Swim holds none of (a mail the owner sent that no one answered), as its mailbox gives it, for
    its page: kept as whole_conversation keeps one, so it is fetched once. KeyError when it was never listed here."""
    keep = mail._dir(wid) / "threads" / f"{ck}.json"
    held = store.read_json(keep) or {}
    if held.get("keys"):
        got = [store.read_json(mail._full(wid) / f"{k}.json") for k in held["keys"]]
        if all(m and m.get("v") == mail.FULL for m in got) and got[0]["account"] in mail.boxes(store.workspace(wid)):
            return [{**m, "read": True} for m in got]
    acc, tid = _WHERE.get(ck) or ("", "")
    svc = mail._service(wid, {"account": acc}) if acc else None
    if not svc or not tid:
        raise KeyError(ck)
    me = mail._me(acc)
    try:
        got = [mail._keep(wid, {**m, "me": m["from"]["address"] == me}) for m in svc.thread(acc, tid) if "TRASH" not in m["labels"]]
    except (composio.Error, mailboxes.Error) as exc:
        raise KeyError(ck) from exc
    if not got:
        raise KeyError(ck)
    got.sort(key=lambda m: m["date"])
    keep.parent.mkdir(parents=True, exist_ok=True)
    store.write_json(keep, {"last": got[-1]["key"], "keys": [m["key"] for m in got]})
    return [{**m, "read": True} for m in got]


def _svc(wid: str, account: str):
    app = _boxes(wid, "drafts").get(account)
    if not app:
        raise mail.Error("This mailbox is no longer ticked in the workspace's Preferences.")
    return mail.SERVICES[app]


def open_draft(wid: str, account: str, mid: str) -> dict:
    """A draft the owner clicks: a reply opens in its conversation (`key`), where its card edits it; a new email
    comes whole, for the Cmd+M sheet. Two calls to the mailbox (its draft id, then the draft)."""
    d = _svc(wid, account).draft_whole(account, mid)
    ck = mail.key(account, d["thread"]) if d.get("thread") else ""
    others = ck and any(mail._conv(m) == ck and not mail.is_draft(m) for m in mail._box(wid)["messages"].values())
    if ck and (d.get("replies") or others):
        _WHERE[ck] = (account, d["thread"])
        return {"reply": True, "key": ck}
    addrs = lambda xs: ", ".join(x["address"] for x in xs or [] if x.get("address"))  # noqa: E731
    return {"reply": False, "account": account, "did": d["did"], "to": addrs(d.get("to")), "cc": addrs(d.get("cc")),
            "bcc": addrs(d.get("bcc")), "subject": d.get("subject", ""), "body": mail.draft_text(d),
            "files": len(d.get("files") or []), "url": d.get("url", "")}


def save_new(wid: str, account: str, did: str, do: str, fields: dict) -> dict:
    """A new email's draft edited in the Cmd+M sheet: written again (`draft`), or sent from there (`send`). The
    owner's only (the route refuses an agent)."""
    if do not in ("draft", "send"):
        raise ValueError("Say draft or send.")
    to, cc, bcc = (compose.addresses(fields.get(k)) for k in ("to", "cc", "bcc"))
    if do == "send" and not to:
        raise ValueError("Say who it goes to.")
    attached = []
    for r in dict.fromkeys(str(x) for x in fields.get("attach") or [] if x):
        try:
            attached.append(compose.path_of(wid, r))
        except KeyError:
            raise ValueError(f"The file {r.rsplit('/', 1)[-1]} is gone: take it off the email.") from None
    m = {"to": to, "cc": cc, "bcc": bcc, "subject": " ".join(str(fields.get("subject") or "").split())[:300],
         "body": str(fields.get("body") or "")[:compose.BODY_MAX], "attached": attached}
    did = _svc(wid, account).keep_new(account, did, m, do == "send")
    forget(account)
    return {"account": account, "done": do, "draft": did}


def discard(wid: str, account: str, mid: str) -> dict:
    """The owner's Discard on a row: the draft deleted from the mailbox's drafts."""
    svc = _svc(wid, account)
    svc.drop_draft(account, svc.draft_id(account, {"id": mid}))
    forget(account)
    return {"dropped": True}
