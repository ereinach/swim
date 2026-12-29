"""Emails an agent writes for the owner, in an `email` block of its reply.

The block is a mail ready to go: a few header lines, a blank line, then the body.

    ```email
    to: Jean-Sébastien Bouchard <jean-sebastien@example.com>
    cc: someone@example.com
    subject: The pricing grid
    from: work                 (optional: which mailbox, by its label or its address)
    reply: <conversation key>  (optional: a reply in that conversation of the Inbox)
    attach: <path>, <path>     (optional: files of the thread's uploads or of the knowledge base, sent along)

    Salut JS, …

    ![The new grid](<path>)    (optional: an image of the same places, shown at this spot of the body)
    ```

Files are read from two places only, the workspace's uploads (what the owner pasted or dropped into a thread) and
its knowledge base, and kept on the email by where they are there (`uploads/<id>/<name>`, `knowledge/<path>`): `files`
puts each path the agent wrote that way, and lists the ones found nowhere (`missing`). An email with files goes as one
whole message (mime.py) through the mailbox's own API (`out`), a reply into its conversation; one without goes as before.
The owner's own new email (Cmd+M, `write`) takes files too: uploaded from the sheet, named by their `uploads/` ref.

It is kept on the message (`emails`), and drawn as a card the owner edits in place (`web/compose.js`). From
there the owner saves it as a draft in the mailbox, or sends it. Only the owner does: the route refuses an
agent. What went out is kept on the card, as it went.

What the owner types in a card is saved on the message as they type (`edit`), not only when it goes: the text the
agent wrote is kept beside it (`written`, for Undo), with when it changed (`edited`). The agent is told the text as
the owner left it at the start of its next turn (`told`), once per change.

Standard library only, but for the mailboxes, which mail.py reaches.
"""
from __future__ import annotations

import mimetypes
import re
import sys
from datetime import datetime
from email.utils import getaddresses
from pathlib import Path

from . import composio, mail, mime, store

EMAIL_RE = re.compile(r"```(?:email|message)[ \t]*\n(.*?)```", re.S)  # a `message` is a reply on LinkedIn
HEADS = ("to", "cc", "bcc", "subject", "from", "reply", "later", "attach")
FIELDS = ("to", "cc", "bcc", "subject", "body", "attach")  # what the owner may change in a card
BODY_MAX = 50_000


def addresses(value) -> list[str]:
    """`Name <a@b>, c@d` or a list of them, as they were written, one each."""
    raw = ", ".join(value) if isinstance(value, list) else str(value or "")
    return [f"{n} <{a}>" if n else a for n, a in getaddresses([raw]) if "@" in a]


def bare(value: list[str]) -> list[str]:
    """The addresses alone, as the mailboxes take them."""
    return [a for _, a in getaddresses([", ".join(value)]) if a]


def parse_email(text: str) -> tuple[str, list[dict] | None]:
    """Split a reply into (text without email blocks, the emails they hold, in order)."""
    found = []
    for block in EMAIL_RE.findall(text):
        lines, heads = block.strip("\n").splitlines(), {}
        while lines:
            m = re.match(r"^\s*(\w+)\s*:\s*(.*)$", lines[0])
            if not m or m.group(1).lower() not in HEADS:
                break
            heads[m.group(1).lower()] = m.group(2).strip()
            lines.pop(0)
        body = "\n".join(lines).strip("\n")
        if not heads and not body.strip():
            continue
        found.append({"to": addresses(heads.get("to")), "cc": addresses(heads.get("cc")), "bcc": addresses(heads.get("bcc")),
                      "subject": " ".join(heads.get("subject", "").split())[:300], "from": heads.get("from", "")[:120],
                      "reply": heads.get("reply", "").strip("`<> ")[:200], "body": body[:BODY_MAX]}
                     | ({"later": heads["later"]} if _when(heads.get("later")) else {})
                     | ({"attach": [x.strip() for x in heads["attach"].split(",") if x.strip()]} if heads.get("attach") else {}))
    return (EMAIL_RE.sub("", text).strip(), found) if found else (text, None)


def _when(at) -> datetime | None:
    try:
        return datetime.fromisoformat(str(at).strip())
    except ValueError:
        return None


# ------------------------------------------------------------- files: attachments and images in the body

ROOTS = ("uploads", "knowledge")  # the places of a workspace's state an email's files may come from


def resolve(wid: str, raw: str) -> str | None:
    """Where a file the agent named is, as `uploads/<id>/<name>` or `knowledge/<path>`, or None when it is in neither.
    It may be written as a path (absolute, or from `.swim/`, or in the knowledge base), a `swim:doc/` pointer, or an
    upload's folder that holds one file."""
    raw = str(raw or "").strip().strip("`<>\"' ")
    raw = re.sub(r"^swim:doc/[^/]+/", "", raw)
    if not raw:
        return None
    sd = store.state_dir(wid)
    places = [Path(raw)] if Path(raw).is_absolute() else [sd / raw.removeprefix(".swim/"), sd / "knowledge" / raw]
    for p in places:
        try:
            p = p.resolve()
        except OSError:
            continue
        for name in ROOTS:
            root = (sd / name).resolve()
            if not p.is_relative_to(root):
                continue
            if p.is_dir() and name == "uploads":
                inside = [f for f in p.iterdir() if f.is_file()]
                p = inside[0] if len(inside) == 1 else p
            if p.is_file():
                return f"{name}/{p.relative_to(root).as_posix()}"
    return None


def path_of(wid: str, ref: str) -> Path:
    """The file of a reference `resolve` gave. KeyError when it is not one, or the file is gone."""
    if resolve(wid, ref) != ref:
        raise KeyError(ref)
    return store.state_dir(wid) / ref


def _file(wid: str, ref: str) -> dict:
    p = path_of(wid, ref)
    return {"ref": ref, "name": p.name, "size": p.stat().st_size, "type": mimetypes.guess_type(p.name)[0] or ""}


def files(wid: str, emails: list[dict]) -> list[dict]:
    """Each email's files found where they are: its `attach` as the files (ref, name, size, type), each image of its
    body written by its ref; what was found nowhere is listed (`missing`), for the card to say."""
    for e in emails:
        missing, found = [], []
        for raw in e.pop("attach", None) or []:
            ref = resolve(wid, raw)
            if ref:
                found.append(_file(wid, ref))
            else:
                missing.append(raw)

        def image(m: re.Match) -> str:
            ref = resolve(wid, m[2])
            if not ref:
                missing.append(m[2].strip())
                return m[0]
            return f"![{m[1]}]({ref})"
        e["body"] = mime.IMAGE.sub(image, e["body"])
        e |= ({"attach": list({f["ref"]: f for f in found}.values())} if found else {}) | ({"missing": missing} if missing else {})
    return emails


def _parts(wid: str, e: dict) -> tuple[dict[str, Path], list[Path]]:
    """The email's files as they go: its body's images (by ref) and its attachments. A file gone is said."""
    images, out = {}, []
    for m in mime.IMAGE.finditer(e.get("body") or ""):
        try:
            images[m[2].strip()] = path_of(wid, m[2].strip())
        except KeyError:
            raise ValueError(f"The image {m[2].strip()} is not found: take its line out of the text.") from None
    for f in e.get("attach") or []:
        try:
            out.append(path_of(wid, f["ref"]))
        except KeyError:
            raise ValueError(f"The file {f.get('name') or f['ref']} is gone: take it off the email.") from None
    return images, out


def channel(wid: str, emails: list[dict]) -> list[dict]:
    """Each reply that answers a web session's conversation (LinkedIn) says so (`channel`, and `with`, who it goes to):
    it has no subject nor addresses, and goes as the session sends (mail.send, mail.draft)."""
    for e in emails:
        if not e.get("reply"):
            continue
        try:
            ms = sorted((m for m in mail._box(wid)["messages"].values() if mail._conv(m) == e["reply"]), key=lambda m: m["date"])
        except Exception:
            ms = []
        if ms and str(ms[-1]["account"]).startswith("web:"):
            them = next((m["from"]["name"] for m in reversed(ms) if not m.get("me") and m["from"].get("name")), "")
            e |= {"channel": ms[-1]["app"], "with": them}
    return emails


def mailboxes(wid: str) -> list[dict]:
    """The workspace's mailboxes an email may go from: Gmail and Outlook, as Settings names them."""
    known = {a["id"]: a for a in composio.public()["accounts"]}
    return [{"id": acc, "app": app, "name": (known.get(acc) or {}).get("name", ""), "alias": (known.get(acc) or {}).get("alias", "")}
            for acc, app in mail.boxes(store.workspace(wid)).items() if app in mail.EMAIL]


def pick(boxes: list[dict], hint: str) -> str:
    """The mailbox a block names (`from:`, a label or an address), else the first."""
    hint = hint.strip().lower()
    for b in boxes:
        if hint and hint in (b["alias"].lower(), b["name"].lower(), b["id"].lower()):
            return b["id"]
    for b in boxes:
        if hint and hint in b["name"].lower():
            return b["id"]
    return boxes[0]["id"] if boxes else ""


def _find(t: dict, message: int, item: int) -> dict:
    m = next((x for x in t["messages"] if x["id"] == message and x.get("emails")), None)
    if m is None or not 0 <= item < len(m["emails"]):
        raise KeyError(message)
    return m


def go(wid: str, tid: str, message: int, item: int, do: str, fields: dict, account: str = "", at: str = "") -> dict:
    """Save the email as a draft in its mailbox (`draft`) or send it (`send`), as the owner left it. Returns the thread.

    A reply (`reply` on the block) goes into its conversation; a new email starts one."""
    if do not in ("draft", "send", "later", "unlater", "edit", "undo"):
        raise ValueError("Say draft, send, later, edit or undo.")
    if do == "later" and (_when(at) is None or _when(at) <= datetime.now(_when(at).tzinfo)):
        raise ValueError("Pick a time in the future.")
    e = {**_find(store.get_thread(wid, tid), message, item)["emails"][item]}
    if e.get("sent"):
        raise ValueError("This email has gone already.")
    e = _changed(e, e.get("written") or {} if do == "undo" else fields)
    images, attached = _parts(wid, e) if do in ("draft", "send", "later") else ({}, [])
    if images or attached:
        if e.get("channel"):
            raise ValueError("A chat message (LinkedIn, X, Instagram, WhatsApp) carries no file: take them out.")
    if do in ("edit", "undo"):  # what the owner typed, kept on the message as they type it: nothing goes
        return _done(wid, tid, message, item, e, "edit", account if do == "edit" else "")
    if do == "unlater":
        _queue(wid, tid, message, item, None)
        return _done(wid, tid, message, item, {k: v for k, v in e.items() if k != "scheduled"}, "edit", e.get("account", ""))
    if do == "later":  # kept as the owner left it, sent by the clock at that time
        if not e.get("channel") and not e["to"]:
            raise ValueError("Say who it goes to.")
        _queue(wid, tid, message, item, at)
        return _done(wid, tid, message, item, e | {"scheduled": at.strip()}, "edit", account if any(b["id"] == account for b in mailboxes(wid)) else "")
    if e.get("channel"):  # a reply on LinkedIn: kept as the conversation's draft, or put in the outbox
        if do == "draft":
            mail.draft(wid, e["reply"], e["body"])
        else:
            mail.send(wid, e["reply"], "reply", [], [], e["body"])
        return _done(wid, tid, message, item, e, do, "")
    if not e["to"]:
        raise ValueError("Say who it goes to.")
    boxes = mailboxes(wid)
    account = account if any(b["id"] == account for b in boxes) else pick(boxes, e.get("from", ""))
    if not account:
        raise ValueError("No mailbox is ticked in this workspace: tick one under Apps in its Preferences.")
    app = next(b["app"] for b in boxes if b["id"] == account)
    if (images or attached) and e.get("reply"):  # into its conversation, sent or left as a draft there
        mail.send(wid, e["reply"], "all", bare(e["to"]), bare(e["cc"] + e["bcc"]), e["body"],
                  {"subject": e["subject"], "images": images, "attached": attached}, do == "draft")
    elif images or attached:  # one whole message, through the mailbox's own API
        mail.SERVICES[app].out(account, {"to": e["to"], "cc": e["cc"], "bcc": e["bcc"], "subject": e["subject"], "body": e["body"],
                                         "images": images, "attached": attached}, do == "draft")
    elif do == "send" and e.get("reply"):
        mail.send(wid, e["reply"], "all", bare(e["to"]), bare(e["cc"] + e["bcc"]), e["body"])
    else:
        svc = mail.SERVICES[app]
        (svc.draft if do == "draft" else svc.compose)(account, bare(e["to"]), bare(e["cc"]), bare(e["bcc"]), e["subject"], e["body"])
    return _done(wid, tid, message, item, e, do, account)


def _changed(e: dict, fields: dict) -> dict:
    """The email with the owner's fields put in. The agent's own text is kept the first time it changes (`written`),
    with when it changed last (`edited`); back to the agent's text, both go."""
    before = {k: e.get(k) for k in FIELDS}
    if "attach" in fields:  # the owner takes files off (Undo puts them back): only the email's own files are kept
        pool = {f["ref"]: f for f in [*((e.get("written") or {}).get("attach") or []), *(e.get("attach") or [])]}
        keep = [pool[r] for r in dict.fromkeys(x.get("ref") if isinstance(x, dict) else x for x in fields["attach"] or []) if r in pool]
        e["attach"] = keep
    e |= {k: addresses(fields[k]) for k in ("to", "cc", "bcc") if k in fields}
    e |= {k: str(fields[k]) for k in ("subject", "body") if k in fields}
    e["subject"], e["body"] = " ".join(str(e.get("subject") or "").split())[:300], str(e.get("body") or "")[:BODY_MAX]
    if not e.get("attach"):
        e.pop("attach", None)
    now = {k: e.get(k) for k in FIELDS}
    if now == (e.get("written") or before):
        for k in ("written", "edited", "told"):
            e.pop(k, None)
    elif now != before:
        e.setdefault("written", before)
        e["edited"] = store.now()
        e.pop("told", None)  # changed again: the agent hears of it again
    return e


def told(t: dict) -> str:
    """The emails of the thread the owner changed since the agent last heard of them, as the owner left them, for the
    agent's next turn; each is marked told (call it under the store's lock, and save the thread)."""
    out = []
    for m in t["messages"]:
        for k, e in enumerate(m.get("emails") or []):
            if not e.get("edited") or e.get("told"):
                continue
            e["told"] = True
            state = "it was sent" if e.get("sent") else "it is saved as a draft in the mailbox" if e.get("drafted") else \
                    "it is set to go later" if e.get("scheduled") else "it waits on its card, neither sent nor saved"
            heads = "" if e.get("channel") else "".join(f"{h}: {', '.join(e[h]) if isinstance(e[h], list) else e[h]}\n"
                                                         for h in ("to", "cc", "bcc", "subject") if e.get(h)) + \
                ("attach: " + ", ".join(f["ref"] for f in e["attach"]) + "\n" if e.get("attach") else "")
            out.append(f"(From Swim: the owner changed email {k + 1} of your reply of {m['time'][:16].replace('T', ' ')}; {state}."
                       f" This is its text now: build on it, not on what you wrote.)\n```text\n{heads}{chr(10) if heads else ''}{e['body']}\n```")
    return "\n\n".join(out)


def write(wid: str, do: str, fields: dict, account: str = "", at: str = "") -> dict:
    """A new email the owner wrote themselves (no thread): saved as a draft or sent from a ticked mailbox, now or `later`."""
    if do not in ("draft", "send", "later"):
        raise ValueError("Say draft, send or later.")
    if do == "later" and (_when(at) is None or _when(at) <= datetime.now(_when(at).tzinfo)):
        raise ValueError("Pick a time in the future.")
    to, cc, bcc = (addresses(fields.get(k)) for k in ("to", "cc", "bcc"))
    if not to:
        raise ValueError("Say who it goes to.")
    subject, body = " ".join(str(fields.get("subject") or "").split())[:300], str(fields.get("body") or "")[:BODY_MAX]
    refs = [r for r in dict.fromkeys(str(x) for x in fields.get("attach") or []) if r]  # files the owner added to the sheet
    attached = []
    for r in refs:
        try:
            attached.append(path_of(wid, r))
        except KeyError:
            raise ValueError(f"The file {Path(r).name} is gone: take it off the email.") from None
    boxes = mailboxes(wid)
    if not any(b["id"] == account for b in boxes):
        account = pick(boxes, "")
    if not account:
        raise ValueError("No mailbox is ticked in this workspace: tick one under Apps in its Preferences.")
    if do == "later":  # kept in the queue with what it says, sent by the clock
        with store.lock:
            store.write_json(_later_path(wid), [*(store.read_json(_later_path(wid)) or []), {"tid": "", "message": 0, "item": 0, "at": at.strip(),
                             "new": {"to": to, "cc": cc, "bcc": bcc, "subject": subject, "body": body, "account": account} | ({"attach": refs} if refs else {})
                             | ({"html": fields["html"], "sig": fields.get("sig", True) is not False} if fields.get("html") else {})}])
        return {"account": account, "done": do}
    svc = mail.SERVICES[next(b["app"] for b in boxes if b["id"] == account)]
    if fields.get("html"):  # the writer's (web/mailwriter.js): HTML, its images by ref, the signature unless taken off
        from . import mailwrite, richtext
        images, attached = mailwrite._files(wid, str(fields["html"]), refs)
        html_body = str(fields["html"])[:mailwrite.HTML_MAX]
        svc.out(account, {"to": to, "cc": cc, "bcc": bcc, "subject": subject, "body": richtext.plain(richtext.clean(html_body)),
                          "html": html_body, "sig": fields.get("sig", True) is not False, "images": images, "attached": attached}, do == "draft")
    elif attached:
        svc.out(account, {"to": to, "cc": cc, "bcc": bcc, "subject": subject, "body": body, "images": {}, "attached": attached}, do == "draft")
    else:
        (svc.draft if do == "draft" else svc.compose)(account, bare(to), bare(cc), bare(bcc), subject, body)
    return {"account": account, "done": do}


def _done(wid: str, tid: str, message: int, item: int, e: dict, do: str, account: str) -> dict:
    with store.lock:  # read again: the thread may have moved while the mail went
        t = store.get_thread(wid, tid)
        m = _find(t, message, item)
        stamp = {"sent": store.now()} if do == "send" else {"drafted": store.now()} if do == "draft" else {}
        if do != "edit":
            e = {k: v for k, v in e.items() if k not in ("scheduled", "failed")}
        m["emails"][item] = {**e, "account": account or e.get("account", ""), **stamp}
        if all(x.get("sent") or x.get("drafted") for x in m["emails"]):
            t["needs_you"] = False
            from . import h2h
            h2h.gone(t)  # a reply Swim prepared by itself is no longer waiting for the owner
        store.save_thread(t)
    return t


# ------------------------------------------------------------- later: sent by the clock

def _later_path(wid: str):
    return store.state_dir(wid) / "runs" / "later.json"


def _queue(wid: str, tid: str, message: int, item: int, at: str | None) -> None:
    """The emails waiting for their time: one line each, `at` None takes it out."""
    with store.lock:
        q = [x for x in (store.read_json(_later_path(wid)) or []) if (x["tid"], x["message"], x["item"]) != (tid, message, item)]
        if at:
            q.append({"tid": tid, "message": message, "item": item, "at": at.strip()})
        store.write_json(_later_path(wid), q)


def due(wid: str, now: datetime | None = None) -> int:
    """Send the emails whose time has come, as the owner left them. One that fails is not tried again: the card says why."""
    now, sent = now or datetime.now().astimezone(), 0
    for x in list(store.read_json(_later_path(wid)) or []):
        at = _when(x["at"])
        if at is None or (at if at.tzinfo else at.astimezone()) > now:
            continue
        with store.lock:
            store.write_json(_later_path(wid), [y for y in (store.read_json(_later_path(wid)) or []) if y != x])
        if x.get("new"):
            try:
                write(wid, "send", x["new"], x["new"]["account"])
                sent += 1
            except Exception as exc:
                print(f"The email of {wid} set for later was not sent: {exc}", file=sys.stderr)
            continue
        try:
            e = store.get_thread(wid, x["tid"])["messages"]
            go(wid, x["tid"], x["message"], x["item"], "send", {}, next((m["emails"][x["item"]].get("account", "") for m in e if m["id"] == x["message"]), ""))
            sent += 1
        except Exception as exc:
            print(f"The email of {wid}/{x['tid']} was not sent: {exc}", file=sys.stderr)
            try:
                with store.lock:
                    t = store.get_thread(wid, x["tid"])
                    m = next(m for m in t["messages"] if m["id"] == x["message"])
                    m["emails"][x["item"]] |= {"failed": str(exc)[:300]}
                    m["emails"][x["item"]].pop("scheduled", None)
                    store.save_thread(t)
            except Exception:
                pass
    return sent
