"""Mailboxes: the services mail is fetched from, one class each, read through Composio's API with no model (mail.py
keeps and sorts what they bring). Each says how to fetch, how to tell the owner's conversations, how to mark spam,
archive and answer, who the owner wrote to and what one address sent them (directory.py), and how to read what it
answers into one message as Swim keeps it. Adding a service is adding a class to SERVICES.

A web session (sessions.py), LinkedIn's messages read by the desktop app with the owner's sign-in, is a mailbox too
(`Session`), read-only.
"""
from __future__ import annotations

import base64
import hashlib
import html
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses, parseaddr

from . import composio, richtext, sessions, store

PAGE = 25  # messages asked for in one call; halved while Composio finds the answer too large
BODY = 20000  # characters of a body kept


class Error(ValueError):
    """The service said no. The message is written for the owner."""


def key(account: str, mid: str) -> str:
    """A message's id in Swim: short, and safe in an address."""
    return hashlib.sha1(f"{account}\n{mid}".encode()).hexdigest()[:16]


# One entry per service: how to fetch, how to tell the owner's conversations, how to mark spam,
# who the owner wrote to and what one address sent them (directory.py), and how to read what it answers. Adding a service is adding an entry.

def _run(slug: str, account: str, arguments: dict) -> dict:
    got = composio._call("POST", f"/tools/execute/{slug}",
                         {"connected_account_id": account, "user_id": composio.user(), "arguments": arguments})
    if not got.get("successful", True):
        raise Error(f"{slug} failed: {got.get('error') or 'no reason given'}")
    return got.get("data") or {}


def _paged(page) -> list[dict]:
    """Every message `page(size, token) -> (messages, next token)` gives, PAGE at a time.

    A page of full messages can be more than Composio passes on (413): the same page is asked again,
    half as large, down to one message.
    """
    out, token, size = [], "", PAGE
    while True:
        try:
            got, token = page(size, token)
        except composio.Error as exc:
            if exc.status != 413 or size == 1:
                raise
            size //= 2
            continue
        out += got
        if not token:
            break
    return out


def _list(data: dict, *names: str) -> list[dict]:
    for n in names:
        v = data.get(n)
        if isinstance(v, list):
            return v
    inner = data.get("response_data") or data.get("data")
    return _list(inner, *names) if isinstance(inner, dict) else []


def _text(raw: str) -> str:
    """An HTML body as plain text."""
    raw = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", "", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", raw)
    return re.sub(r"\n{3,}", "\n\n", html.unescape(re.sub(r"<[^>]+>", "", raw))).strip()


def _when(v) -> str:
    """A date as the service gives it, as ISO with an offset."""
    s = str(v or "").strip()
    if re.fullmatch(r"\d{12,}", s):  # milliseconds
        return datetime.fromtimestamp(int(s) / 1000, timezone.utc).isoformat(timespec="seconds")
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat(timespec="seconds")
    except ValueError:
        return store.now()


def _who(name: str, address: str) -> dict:
    return {"name": (name or "").strip().strip('"'), "address": (address or "").strip().lower()}


def _decode(data: str, charset: str = "") -> str:
    """A part's bytes as text. Composio hands parts over as UTF-8 whatever charset they still declare (an Outlook
    mail says Windows-1252), so UTF-8 comes first: text in another charset is almost never valid UTF-8."""
    raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode(charset or "cp1252")
    except (LookupError, UnicodeDecodeError):
        return raw.decode("utf-8", "replace")


def _parts(p: dict):
    yield p
    for c in p.get("parts") or []:
        yield from _parts(c)


def _whole(payload: dict) -> dict:
    """A Gmail payload's HTML (or its text when it has none), the images its HTML shows by `cid:`, and the files
    attached (`files`, each fetched with `Gmail.file`)."""
    found, inline, files = {}, [], []
    for p in _parts(payload or {}):
        heads = {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in p.get("headers") or [] if isinstance(h, dict)}
        mime, body = str(p.get("mimeType") or "").lower(), p.get("body") or {}
        cid = heads.get("content-id", "").strip().strip("<>")
        if cid and body.get("attachmentId"):
            inline.append({"cid": cid, "att": body["attachmentId"], "name": str(p.get("filename") or ""), "type": mime})
        elif p.get("filename") and body.get("attachmentId"):
            files.append({"att": body["attachmentId"], "name": str(p["filename"]), "type": mime, "size": int(body.get("size") or 0)})
        elif mime in ("text/html", "text/plain") and body.get("data") and not p.get("filename") and mime not in found:
            charset = (re.search(r'charset="?([\w-]+)', heads.get("content-type", ""), re.I) or [None, ""])[1]
            found[mime] = _decode(body["data"], charset)
    return {"html": found.get("text/html", ""), "text": found.get("text/plain", ""), "inline": inline, "files": files}


def _one_click(heads: dict) -> bool:
    """RFC 8058: the sender takes an unsubscribe by one POST (solicit.py)."""
    return "list-unsubscribe=one-click" in heads.get("list-unsubscribe-post", "").replace(" ", "").lower()


def _has(people: list, address: str) -> bool:
    """Whether a contacts answer holds the address (solicit.py's guard)."""
    a = address.lower()
    for p in people:
        p = p.get("person", p) if isinstance(p, dict) else {}
        for e in p.get("emailAddresses") or p.get("emailaddresses") or []:
            if str((e or {}).get("value") or (e or {}).get("address") or "").strip().lower() == a:
                return True
    return False


class Gmail:
    app = "gmail"
    PAGES = 5  # pages of 500 ids asked for when looking for what is unread

    @staticmethod
    def fetch(account: str, since: datetime) -> list[dict]:
        def page(size: int, token: str):
            data = _run("GMAIL_FETCH_EMAILS", account, {
                "query": f"after:{int(since.timestamp())} -in:sent -in:chats", "max_results": size,
                "verbose": True, "include_payload": True, **({"page_token": token} if token else {})})
            return [Gmail.read(account, m) for m in _list(data, "messages")], data.get("nextPageToken") or ""
        return _paged(page)

    @staticmethod
    def sent(account: str, since: datetime) -> list[str]:
        data = _run("GMAIL_FETCH_EMAILS", account, {"query": f"in:sent after:{int(since.timestamp())}",
                                                    "max_results": 500, "ids_only": True})
        return [str(m.get("threadId")) for m in _list(data, "messages") if m.get("threadId")]

    @staticmethod
    def unread(account: str, since: datetime) -> set[str] | None:
        """The ids of the messages still unread since then, or None when the answer was not whole."""
        out, token = set(), ""
        for _ in range(Gmail.PAGES):
            try:
                data = _run("GMAIL_FETCH_EMAILS", account, {
                    "query": f"is:unread after:{int(since.timestamp())} -in:sent -in:chats", "max_results": 500,
                    "ids_only": True, **({"page_token": token} if token else {})})
            except composio.Error as exc:  # too large for Composio (413): what is read stays as it was
                if exc.status == 413:
                    return None
                raise
            out |= {str(m.get("messageId") or m.get("id")) for m in _list(data, "messages")}
            token = data.get("nextPageToken") or ""
            if not token:
                return out
        return None

    @staticmethod
    def _headers(account: str, query: str, pages: int) -> list[dict]:
        """Messages without their bodies: who, to whom, when, the subject and the conversation."""
        out, token = [], ""
        for _ in range(pages):
            data = _run("GMAIL_FETCH_EMAILS", account, {"query": query, "max_results": 100, "verbose": False,
                                                        "include_payload": False, **({"page_token": token} if token else {})})
            out += [Gmail.read(account, m) for m in _list(data, "messages")]
            token = data.get("nextPageToken") or ""
            if not token:
                break
        return out

    @staticmethod
    def wrote(account: str, since: datetime) -> list[dict]:
        """The mail the owner sent since then, without bodies: who they wrote to."""
        return Gmail._headers(account, f"in:sent after:{int(since.timestamp())}", 50)

    @staticmethod
    def received(account: str, address: str, since: datetime) -> list[dict]:
        """The mail this address sent the owner since then, without bodies."""
        return Gmail._headers(account, f"from:{address} after:{int(since.timestamp())}", 5)

    @staticmethod
    def labels(account: str) -> dict[str, str]:
        """The owner's own labels, id -> name (Gmail's own, INBOX and the categories, are left out)."""
        data = _run("GMAIL_LIST_LABELS", account, {})
        return {str(x["id"]): str(x.get("name") or "") for x in _list(data, "labels")
                if isinstance(x, dict) and x.get("id") and x.get("name") and str(x.get("type", "user")).lower() == "user"}

    @staticmethod
    def spam(account: str, ids: list[str]) -> None:
        for mid in ids:
            _run("GMAIL_ADD_LABEL_TO_EMAIL", account, {"message_id": mid, "add_label_ids": ["SPAM"], "remove_label_ids": ["INBOX"]})

    @staticmethod
    def unspam(account: str, ids: list[str]) -> None:
        for mid in ids:
            _run("GMAIL_ADD_LABEL_TO_EMAIL", account, {"message_id": mid, "add_label_ids": ["INBOX"], "remove_label_ids": ["SPAM"]})

    @staticmethod
    def contact(account: str, address: str) -> bool:
        """Whether the address is in the owner's Google contacts, "other contacts" included. Raises when they
        cannot be read (the connection lacks the contacts scope): the caller then marks nothing as spam."""
        data = _run("GMAIL_SEARCH_PEOPLE", account, {"query": address, "other_contacts": True, "page_size": 30,
                                                     "person_fields": "emailAddresses"})
        return _has(_list(data, "results", "people", "otherContacts", "connections"), address)

    @staticmethod
    def archive(account: str, ms: list[dict], back: bool = False) -> None:
        """Out of the inbox, the whole conversation, as Gmail's own Archive does; `back` puts it back."""
        for thread in dict.fromkeys(m["thread"] for m in ms if m["thread"]):
            _run("GMAIL_MODIFY_THREAD_LABELS", account, {"thread_id": thread, ("add_label_ids" if back else "remove_label_ids"): ["INBOX"]})

    @staticmethod
    def mark(account: str, ms: list[dict], read: bool) -> None:
        """Read: the whole conversation, as opening it in Gmail does. Unread: its last message, as Gmail's Mark as unread."""
        if read:
            for thread in dict.fromkeys(m["thread"] for m in ms if m["thread"]):
                _run("GMAIL_MODIFY_THREAD_LABELS", account, {"thread_id": thread, "remove_label_ids": ["UNREAD"]})
        elif ms:
            _run("GMAIL_ADD_LABEL_TO_EMAIL", account, {"message_id": ms[-1]["id"], "add_label_ids": ["UNREAD"], "remove_label_ids": []})

    @staticmethod
    def thread(account: str, thread: str) -> list[dict]:
        """A conversation whole, as Gmail shows it: every message, the owner's own replies too, with its HTML."""
        data = _run("GMAIL_FETCH_MESSAGE_BY_THREAD_ID", account, {"thread_id": thread})
        return [{**Gmail.read(account, m), **_whole(m.get("payload") or {})} for m in _list(data, "messages")]

    @staticmethod
    def message(account: str, mid: str) -> dict:
        m = _run("GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID", account, {"message_id": mid, "format": "full"})
        return {**Gmail.read(account, m), **_whole(m.get("payload") or {})}

    @staticmethod
    def file(account: str, mid: str, f: dict) -> bytes:
        """An attachment's bytes. Composio hands back an address that lasts an hour."""
        got = _run("GMAIL_GET_ATTACHMENT", account, {"message_id": mid, "attachment_id": f["att"], "file_name": f["name"] or "file"})
        url = ((got.get("file") or {}).get("s3url") or "")
        if not url:
            raise Error("Gmail gave no file for this attachment.")
        with urllib.request.urlopen(url, timeout=composio.TIMEOUT) as res:
            return res.read()

    @staticmethod
    def reply(account: str, m: dict, to: list[str], cc: list[str], text: str) -> None:
        _run("GMAIL_REPLY_TO_THREAD", account, {"thread_id": m["thread"], "recipient_email": to[0], "extra_recipients": to[1:],
                                                "cc": cc, "message_body": text, "is_html": False})

    @staticmethod
    def _new(to: list[str], cc: list[str], bcc: list[str], subject: str, body: str) -> dict:
        body, is_html = richtext.rich(body)
        return {"recipient_email": to[0], "extra_recipients": to[1:], "cc": cc, "bcc": bcc, "subject": subject, "body": body, "is_html": is_html}

    @staticmethod
    def compose(account: str, to: list[str], cc: list[str], bcc: list[str], subject: str, body: str) -> None:
        """A new email, sent (an email block, compose.py)."""
        _run("GMAIL_SEND_EMAIL", account, Gmail._new(to, cc, bcc, subject, body))

    @staticmethod
    def draft(account: str, to: list[str], cc: list[str], bcc: list[str], subject: str, body: str) -> None:
        """A new email, left in the mailbox's drafts."""
        _run("GMAIL_CREATE_EMAIL_DRAFT", account, Gmail._new(to, cc, bcc, subject, body))

    @staticmethod
    def forward(account: str, m: dict, to: list[str], cc: list[str], text: str) -> None:
        _run("GMAIL_FORWARD_MESSAGE", account, {"message_id": m["id"], "recipients": to, "cc": cc, "additional_text": text})

    @staticmethod
    def read(account: str, m: dict) -> dict:
        heads = {}
        for h in ((m.get("payload") or {}).get("headers") or []):
            if isinstance(h, dict) and h.get("name"):
                heads[h["name"].lower()] = str(h.get("value") or "")
        sender = parseaddr(str(m.get("sender") or heads.get("from") or ""))
        body = str(m.get("messageText") or "")
        if "<" in body and re.search(r"(?i)<(html|body|div|p|br|table)\b", body):
            body = _text(body)
        thread = str(m.get("threadId") or "")
        labels = [str(x) for x in m.get("labelIds") or []]
        return {"id": str(m.get("messageId") or m.get("id") or ""), "account": account, "app": "gmail", "thread": thread,
                "from": _who(*sender),
                "to": [_who(n, a) for n, a in getaddresses([str(m.get("to") or heads.get("to") or "")]) if a],
                "cc": [_who(n, a) for n, a in getaddresses([heads.get("cc", "")]) if a],
                "subject": str(m.get("subject") or heads.get("subject") or ""),
                "date": _when(m.get("messageTimestamp") or m.get("internalDate")),
                "snippet": html.unescape(str((m.get("preview") or {}).get("body") or m.get("snippet") or body[:200])),
                "body": body[:BODY], "labels": labels,
                "list": heads.get("list-id", ""), "read": bool(labels) and "UNREAD" not in labels,
                "unsubscribe": heads.get("list-unsubscribe", ""), "one_click": _one_click(heads),
                "reply_to": [a.lower() for _, a in getaddresses([heads.get("reply-to", "")]) if a],
                "attachments": [{"name": str(a.get("filename") or ""), "type": str(a.get("mimeType") or "")}
                                for a in m.get("attachmentList") or [] if isinstance(a, dict) and a.get("filename")],
                "url": f"https://mail.google.com/mail/?authuser={{me}}#all/{thread}" if thread else ""}


class Outlook:
    app = "outlook"

    @staticmethod
    def fetch(account: str, since: datetime) -> list[dict]:
        def page(size: int, token: str):
            data = _run("OUTLOOK_LIST_MESSAGES", account, {
                "folder": "inbox", "top": size, "received_date_time_ge": since.astimezone(timezone.utc).isoformat(timespec="seconds"),
                **({"page_token": token} if token else {})})
            return [Outlook.read(account, m) for m in _list(data, "value", "messages")], data.get("next_page_token") or ""
        return _paged(page)

    @staticmethod
    def sent(account: str, since: datetime) -> list[str]:
        data = _run("OUTLOOK_LIST_MESSAGES", account, {
            "folder": "sentitems", "top": 500, "select": ["conversationId"],
            "filter": f"sentDateTime ge {since.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"})
        return [str(m.get("conversationId")) for m in _list(data, "value", "messages") if m.get("conversationId")]

    @staticmethod
    def unread(account: str, since: datetime) -> set[str] | None:
        """The ids of the messages still unread since then, in any folder, or None when the answer was not whole."""
        data = _run("OUTLOOK_LIST_MESSAGES", account, {
            "folder": "allfolders", "top": 1000, "select": ["id"], "is_read": False,
            "received_date_time_ge": since.astimezone(timezone.utc).isoformat(timespec="seconds")})
        if data.get("next_page_token"):
            return None
        return {str(m.get("id")) for m in _list(data, "value", "messages") if m.get("id")}

    @staticmethod
    def _headers(account: str, arguments: dict, pages: int) -> list[dict]:
        out, token = [], ""
        for _ in range(pages):
            data = _run("OUTLOOK_LIST_MESSAGES", account, {
                "top": 500, "select": ["id", "conversationId", "subject", "from", "toRecipients", "ccRecipients",
                                       "receivedDateTime", "sentDateTime", "webLink"],
                **arguments, **({"page_token": token} if token else {})})
            out += [Outlook.read(account, m) for m in _list(data, "value", "messages")]
            token = data.get("next_page_token") or ""
            if not token:
                break
        return out

    @staticmethod
    def wrote(account: str, since: datetime) -> list[dict]:
        """The mail the owner sent since then, without bodies: who they wrote to."""
        return Outlook._headers(account, {"folder": "sentitems", "filter": f"sentDateTime ge {since.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"}, 20)

    @staticmethod
    def received(account: str, address: str, since: datetime) -> list[dict]:
        """The mail this address sent the owner since then, in any folder, without bodies."""
        when = since.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        return Outlook._headers(account, {"folder": "allfolders", "filter": f"from/emailAddress/address eq "
                                          f"'{address.replace(chr(39), '')}' and receivedDateTime ge {when}"}, 2)

    @staticmethod
    def _move(account: str, ids: list[str], to: str) -> None:
        for i in range(0, len(ids), 20):
            _run("OUTLOOK_BATCH_MOVE_MESSAGES", account, {"message_ids": ids[i:i + 20], "destination_id": to})

    @staticmethod
    def spam(account: str, ids: list[str]) -> None:
        Outlook._move(account, ids, "junkemail")

    @staticmethod
    def unspam(account: str, ids: list[str]) -> None:
        Outlook._move(account, ids, "inbox")

    @staticmethod
    def contact(account: str, address: str) -> bool:
        """Whether the address is in the owner's Outlook contacts. Raises when they cannot be read. Not tried on a
        live account yet: a refusal only means nothing is marked as spam."""
        data = _run("OUTLOOK_LIST_CONTACTS", account, {"top": 10, "filter": f"emailAddresses/any(e:e/address eq '{address.replace(chr(39), '')}')"})
        return _has(_list(data, "value", "contacts"), address)

    @staticmethod
    def archive(account: str, ms: list[dict], back: bool = False) -> None:
        """To the Archive folder, the messages Swim holds of the conversation; `back` returns them to the inbox."""
        Outlook._move(account, [m["id"] for m in ms], "inbox" if back else "archive")

    @staticmethod
    def mark(account: str, ms: list[dict], read: bool) -> None:
        """Read: each message Swim holds of the conversation. Unread: its last one."""
        for m in ms if read else ms[-1:]:
            _run("OUTLOOK_UPDATE_EMAIL", account, {"message_id": m["id"], "is_read": read})

    @staticmethod
    def reply(account: str, m: dict, to: list[str], cc: list[str], text: str) -> None:
        """Outlook answers the sender; whoever else is on it goes in Cc. Not tried on a live account yet."""
        _run("OUTLOOK_REPLY_EMAIL", account, {"message_id": m["id"], "comment": text, "cc_emails": to[1:] + cc})

    @staticmethod
    def draft(account: str, to: list[str], cc: list[str], bcc: list[str], subject: str, body: str) -> str:
        """A new email, left in the mailbox's drafts. Returns its id. Not tried on a live account yet."""
        body, is_html = richtext.rich(body)
        got = _run("OUTLOOK_CREATE_DRAFT", account, {"to_recipients": to, "cc_recipients": cc, "bcc_recipients": bcc,
                                                     "subject": subject, "body": body, "is_html": is_html})
        got = got.get("response_data") if isinstance(got.get("response_data"), dict) else got
        return str(got.get("id") or "")

    @staticmethod
    def compose(account: str, to: list[str], cc: list[str], bcc: list[str], subject: str, body: str) -> None:
        """A new email, sent: made a draft, then the draft sent, which takes several recipients
        (OUTLOOK_SEND_EMAIL takes one)."""
        mid = Outlook.draft(account, to, cc, bcc, subject, body)
        if not mid:
            raise Error("Outlook made the draft but gave no id to send it by: it waits in the drafts.")
        _run("OUTLOOK_SEND_DRAFT", account, {"message_id": mid})

    @staticmethod
    def forward(account: str, m: dict, to: list[str], cc: list[str], text: str) -> None:
        _run("OUTLOOK_FORWARD_MESSAGE", account, {"message_id": m["id"], "to_recipients": to + cc, "comment": text})

    @staticmethod
    def read(account: str, m: dict) -> dict:
        def addr(x) -> dict:
            e = (x or {}).get("emailAddress") or {}
            return _who(e.get("name", ""), e.get("address", ""))
        b = m.get("body") or {}
        body = str(b.get("content") or "")
        if str(b.get("contentType") or "").lower() == "html":
            body = _text(body)
        heads = {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in m.get("internetMessageHeaders") or [] if isinstance(h, dict)}
        return {"id": str(m.get("id") or ""), "account": account, "app": "outlook", "thread": str(m.get("conversationId") or ""),
                "from": addr(m.get("from") or m.get("sender")),
                "to": [addr(x) for x in m.get("toRecipients") or []], "cc": [addr(x) for x in m.get("ccRecipients") or []],
                "subject": str(m.get("subject") or ""), "date": _when(m.get("receivedDateTime") or m.get("sentDateTime")),
                "snippet": str(m.get("bodyPreview") or body[:200]), "body": body[:BODY],
                "labels": [str(x) for x in m.get("categories") or []] + (["OUTLOOK_OTHER"] if str(m.get("inferenceClassification") or "").lower() == "other" else []),
                "list": heads.get("list-id", ""), "read": bool(m.get("isRead")),
                "unsubscribe": heads.get("list-unsubscribe", ""), "one_click": _one_click(heads),
                "attachments": [{"name": "attachments", "type": ""}] if m.get("hasAttachments") else [],
                "url": str(m.get("webLink") or "")}


class Session:
    """A web session's messages (sessions.py) as a mailbox, read-only: nothing is sent, marked or moved on the
    service. Archiving archives here only."""

    @staticmethod
    def read(acc: str, m: dict, conv: dict, me: dict) -> dict:
        service, _ = sessions.parse(acc)
        names = ", ".join(p["name"] for p in conv.get("people") or [] if p.get("name"))
        them = [{"name": p["name"], "address": p["url"] or p["urn"]} for p in conv.get("people") or []]
        text = m["text"]
        return {"id": m["id"], "account": acc, "app": service, "thread": m["conversation"], "date": m["date"],
                "from": {"name": me.get("name", "") if m["me"] else m["from"]["name"],
                         "address": me.get("url", "") if m["me"] else m["from"]["url"] or m["from"]["urn"]},
                "to": them if m["me"] else [{"name": me.get("name", ""), "address": me.get("url", "")}], "cc": [],
                "subject": conv.get("title") or (f"{sessions.SERVICES[service]['name']}: {names}" if names else sessions.SERVICES[service]["name"]),
                "snippet": " ".join(text.split())[:200], "body": text, "html": "", "inline": [], "attachments": [],
                "labels": [sessions.SERVICES[service]["label"]], "list": "", "url": conv.get("url", ""), "read": False,
                "me": m["me"], "key": key(acc, m["id"])}

    @staticmethod
    def every(acc: str) -> list[dict]:
        service, home = sessions.parse(acc)
        s, unread = sessions.load(home, service), Session.unread(acc, datetime.now())
        return [{**Session.read(acc, m, s["conversations"].get(m["conversation"]) or {}, s["me"]), "read": m["id"] not in unread}
                for m in sorted(s["messages"].values(), key=lambda m: m["date"])]

    @staticmethod
    def fetch(acc: str, since: datetime) -> list[dict]:
        return [m for m in Session.every(acc) if not m["me"] and m["date"] >= since.isoformat()]

    @staticmethod
    def sent(acc: str, since: datetime) -> list[str]:
        return list(dict.fromkeys(m["thread"] for m in Session.every(acc) if m["me"] and m["date"] >= since.isoformat()))

    @staticmethod
    def unread(acc: str, since: datetime) -> set[str]:
        """The last messages of each conversation the service counts as unread."""
        service, home = sessions.parse(acc)
        s, out = sessions.load(home, service), set()
        by: dict[str, list[dict]] = {}
        for m in sorted(s["messages"].values(), key=lambda m: m["date"]):
            if not m["me"]:
                by.setdefault(m["conversation"], []).append(m)
        for cid, ms in by.items():
            n = (s["conversations"].get(cid) or {}).get("unread", 0)
            out |= {m["id"] for m in ms[-n:]} if n else set()
        return out

    @staticmethod
    def thread(acc: str, thread: str) -> list[dict]:
        return [m for m in Session.every(acc) if m["thread"] == thread]

    @staticmethod
    def message(acc: str, mid: str) -> dict:
        got = [m for m in Session.every(acc) if m["id"] == mid]
        if not got:
            raise KeyError(mid)
        return got[0]

    @staticmethod
    def archive(acc: str, ms: list[dict], back: bool = False) -> None:
        pass  # archived here, not on the service

    @staticmethod
    def mark(acc: str, ms: list[dict], read: bool) -> None:
        pass  # read or unread here, not on the service: the desktop app only reads it

    @staticmethod
    def reply(acc: str, last: dict, to: list[str], cc: list[str], text: str) -> None:
        """Into the outbox: the desktop app sends it (sessions.send). Only on the owner's confirmed click."""
        sessions.send(acc, last["thread"], text)

    @staticmethod
    def _refuse(*args, **kwargs):
        raise Error("Only a reply is sent here: do the rest on the service itself.")

    spam = unspam = forward = contact = _refuse


SERVICES = {s.app: s for s in (Gmail, Outlook)}
EMAIL = tuple(SERVICES)  # the mailboxes proper, which People's directory reads too
SERVICES |= {service: Session for service in sessions.SERVICES}
