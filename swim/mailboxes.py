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
import json
import mimetypes
import re
import secrets
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import formataddr, getaddresses, parseaddr
from pathlib import Path

from . import codes, composio, mime, richtext, sessions, store

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
GMAIL_UP = "https://gmail.googleapis.com/upload/gmail/v1/users/me"
GRAPH = "https://graph.microsoft.com/v1.0/me"
PAGE = 25  # messages asked for in one call; halved while Composio finds the answer too large
BODY = 20000  # characters of a body kept
FOUND = 25  # messages a mailbox's own search gives in one page (mailsearch.py)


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


SENDER_KEPT = 1800  # seconds a mailbox's From line and signature are kept (Gmail.sender)
_SENDERS: dict[str, tuple[float, tuple[str, str]]] = {}
MIME_MAX = 25 * 1024 * 1024  # a whole message, files in: Gmail's own limit (Outlook takes 4 MB this way)


def _proxy(account: str, method: str, url: str, raw: bytes, content_type: str) -> dict:
    """One call to the service's own API, signed in as the account by Composio (its proxy), the body sent as bytes."""
    return _said(composio._call("POST", "/tools/execute/proxy", {
        "endpoint": url, "method": method, "connected_account_id": account, "user_id": composio.user(),
        "binary_body": {"base64": base64.b64encode(raw).decode(), "content_type": content_type}}))


def _json(account: str, method: str, url: str, body: dict | None = None) -> dict:
    """The same, the body as JSON (Microsoft Graph's calls)."""
    return _said(composio._call("POST", "/tools/execute/proxy", {
        "endpoint": url, "method": method, "connected_account_id": account, "user_id": composio.user()} | ({"body": body} if body is not None else {})))


def _said(got: dict) -> dict:
    status = int(got.get("status") or 0)
    if not 200 <= status < 300:
        err = (got.get("data") or {}).get("error") if isinstance(got.get("data"), dict) else None
        why = (err.get("message") if isinstance(err, dict) else err) or got.get("error") or f"status {status}"
        raise Error(f"The mailbox refused the email: {why}")
    return got.get("data") or {}


def _get(account: str, url: str) -> dict:
    got = composio._call("POST", "/tools/execute/proxy", {"endpoint": url, "method": "GET", "connected_account_id": account,
                                                          "user_id": composio.user()})
    return (got.get("data") or {}) if 200 <= int(got.get("status") or 0) < 300 else {}


def _peek(account: str, url: str) -> tuple[int, dict]:
    """One GET to the service's own API (Composio's proxy), with its status: a quick look that tells a refusal apart."""
    got = composio._call("POST", "/tools/execute/proxy", {"endpoint": url, "method": "GET", "connected_account_id": account,
                                                          "user_id": composio.user()})
    data = got.get("data")
    return int(got.get("status") or 0), data if isinstance(data, dict) else {}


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


def _signin(raw) -> dict:
    """A fresh message's sign-in link, read from its body before the HTML becomes text (codes.py). Only what a fetch or a
    quick look brings carries it; mail.fetch takes it off before the mail is kept."""
    link = codes.links(str(raw or ""))
    return {"signin": link} if link else {}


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
            return [{**Gmail.read(account, m), **_signin(m.get("messageText"))} for m in _list(data, "messages")], data.get("nextPageToken") or ""
        return _paged(page)

    @staticmethod
    def recent(account: str, since: datetime, most: int = 10) -> list[dict]:
        """The last few messages received since then, one call, no files: a quick look for a code (codes.py)."""
        data = _run("GMAIL_FETCH_EMAILS", account, {"query": f"after:{int(since.timestamp())} -in:sent -in:chats",
                                                    "max_results": most, "verbose": True, "include_payload": False})
        return [{**Gmail.read(account, m), **_signin(m.get("messageText"))} for m in _list(data, "messages")]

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
    def search(account: str, query: str, page: str = "") -> tuple[list[dict], str]:
        """Gmail's own search, the query as typed (its operators too), one page of FOUND messages without bodies, and the
        token of the next page ("" at the end): mailsearch.py."""
        data = _run("GMAIL_FETCH_EMAILS", account, {"query": query, "max_results": FOUND, "verbose": False,
                                                    "include_payload": False, **({"page_token": page} if page else {})})
        return [Gmail.read(account, m) for m in _list(data, "messages")], str(data.get("nextPageToken") or "")

    @staticmethod
    def _batch(account: str, ids: list[str], add: list[str], remove: list[str]) -> None:
        """Labels added or removed on many messages, a thousand a call (Gmail's batchModify)."""
        ids = list(dict.fromkeys(i for i in ids if i))
        for i in range(0, len(ids), 1000):
            _run("GMAIL_BATCH_MODIFY_MESSAGES", account, {"messageIds": ids[i:i + 1000], **({"addLabelIds": add} if add else {}),
                                                          **({"removeLabelIds": remove} if remove else {})})

    @staticmethod
    def archive_many(account: str, convs: list[list[dict]], back: bool = False) -> None:
        """Many conversations archived (or put back) in one call: the messages Swim holds of each (mailbatch.py)."""
        ids = [m["id"] for ms in convs for m in ms]
        Gmail._batch(account, ids, ["INBOX"] if back else [], [] if back else ["INBOX"])

    @staticmethod
    def mark_many(account: str, convs: list[list[dict]], read: bool) -> None:
        """Many conversations read (every message held) or unread (each one's last message), in one call."""
        ids = [m["id"] for ms in convs for m in ms] if read else [ms[-1]["id"] for ms in convs if ms]
        Gmail._batch(account, ids, [] if read else ["UNREAD"], ["UNREAD"] if read else [])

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
    def sender(account: str) -> tuple[str, str]:
        """The From line and the signature (HTML) of the mailbox's default address, as Gmail's own tools add them. Kept
        `SENDER_KEPT` seconds per account (a minute when Gmail did not answer): a draft is saved at every pause in the
        typing, and the writer shows the signature, so it is never asked each time. The owner's own signature for the
        mailbox (Preferences → Mail & calls, mailwrite.py) wins over Gmail's."""
        hit = _SENDERS.get(account)
        if not hit or time.time() > hit[0]:
            try:
                me = next((x for x in _get(account, f"{GMAIL}/settings/sendAs").get("sendAs") or [] if x.get("isDefault")), {})
                ttl = SENDER_KEPT
            except composio.Error:
                me, ttl = {}, 60
            hit = (time.time() + ttl, (formataddr((str(me.get("displayName") or ""), str(me.get("sendAsEmail") or ""))) if me.get("sendAsEmail") else "",
                                       str(me.get("signature") or "")))
            _SENDERS[account] = hit
        from . import mailwrite
        own = mailwrite.own_signature(account)
        return hit[1][0], own if own is not None else hit[1][1]

    @staticmethod
    def out(account: str, m: dict, draft: bool, reply: dict | None = None) -> None:
        """An email with files (`m`: to, cc, bcc, subject, body, images, attached), as one whole message (mime.py), sent
        or left in the drafts through Gmail's upload address, which takes it as it is. A `reply` (the conversation's last
        message) goes into its conversation: its Message-ID answered (In-Reply-To, References), its subject kept, and
        the thread named beside the message (Gmail's multipart upload), as Gmail asks to thread one."""
        raw = Gmail._raw(account, m, reply)
        where = f"{GMAIL_UP}/{'drafts' if draft else 'messages/send'}"
        if not reply:
            _proxy(account, "POST", f"{where}?uploadType=media", raw, "message/rfc822")
            return
        Gmail._upload(account, "POST", f"{where}?uploadType=multipart", {'message': {"threadId": reply["thread"]}} if draft
                      else {"threadId": reply["thread"]}, raw)

    @staticmethod
    def _upload(account: str, method: str, url: str, meta: dict, raw: bytes) -> dict:
        """Gmail's multipart upload: its JSON (the thread named) beside the whole message."""
        cut = "swim" + secrets.token_hex(12)
        body = (f"--{cut}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                f"{json.dumps(meta)}\r\n--{cut}\r\nContent-Type: message/rfc822\r\n\r\n").encode() \
            + raw + f"\r\n--{cut}--".encode()
        return _proxy(account, method, url, body, f"multipart/related; boundary={cut}")

    @staticmethod
    def draft_id(account: str, d: dict) -> str:
        """The id in Gmail's drafts of `d`, a message of the conversation labelled DRAFT (Gmail names a draft apart
        from its message, whose id changes at each save)."""
        drafts = _get(account, f"{GMAIL}/drafts?maxResults=500").get("drafts") or []
        did = next((str(x.get("id")) for x in drafts if str((x.get("message") or {}).get("id")) == d["id"]), "")
        if not did:
            raise Error("This draft is no longer in Gmail's drafts: it was sent or deleted there.")
        return did

    @staticmethod
    def keep_draft(account: str, did: str, m: dict, reply: dict, send: bool = False) -> str:
        """A reply in the conversation of `reply` kept in the drafts as the owner writes it (`m`: to, cc, body, subject):
        made the first time (no `did`), written again after, and sent from there with `send`. Its quote is left out and
        the mailbox's signature added, as Gmail's own tools write a reply. Returns the draft's id."""
        raw = Gmail._raw(account, {"bcc": [], "images": {}, "attached": [], "subject": reply.get("subject", ""), **m}, reply)
        meta = {"message": {"threadId": reply["thread"]}}
        got = Gmail._upload(account, "PUT", f"{GMAIL_UP}/drafts/{did}?uploadType=multipart", {"id": did, **meta}, raw) if did \
            else Gmail._upload(account, "POST", f"{GMAIL_UP}/drafts?uploadType=multipart", meta, raw)
        did = str((got or {}).get("id") or did)
        if not did:
            raise Error("Gmail kept the draft but gave no id for it: look in its drafts.")
        if send:
            _json(account, "POST", f"{GMAIL}/drafts/send", {"id": did})
        return did

    @staticmethod
    def drop_draft(account: str, did: str) -> None:
        """The owner's Discard: the draft Swim kept for them, deleted from the drafts."""
        _json(account, "DELETE", f"{GMAIL}/drafts/{did}")

    @staticmethod
    def _raw(account: str, m: dict, reply: dict | None) -> bytes:
        """The whole message (mime.py), from the mailbox's default address with its signature; a `reply` answers its
        Message-ID and keeps its subject."""
        sender, signature = Gmail.sender(account)
        subject, heads = m["subject"], {}
        if reply:
            got = _get(account, f"{GMAIL}/messages/{reply['id']}?format=metadata&metadataHeaders=Message-ID"
                                "&metadataHeaders=References&metadataHeaders=Subject")
            hs = {str(h.get("name", "")).lower(): str(h.get("value") or "") for h in (got.get("payload") or {}).get("headers") or []}
            if hs.get("message-id"):
                heads = {"In-Reply-To": hs["message-id"], "References": f"{hs.get('references', '')} {hs['message-id']}".strip()}
            was = hs.get("subject") or reply.get("subject") or ""
            subject = was if re.match(r"(?i)re\s*:", was) else f"Re: {was}" if was else subject
        raw = mime.build(sender, m["to"], m["cc"], m["bcc"], subject, m["body"], m["images"], m["attached"],
                         signature if m.get("sig", True) else "", heads, m.get("html", ""), m.get("quote", ""))
        if len(raw) > MIME_MAX:
            raise Error(f"With its files this email weighs {len(raw) // (1024 * 1024)} MB, more than the 25 MB a mailbox "
                        "takes: leave out a file, or share it by a link.")
        return raw

    MOVES = True  # changed() says what was read and archived: a watched fetch need not ask what is unread
    HISTORY = 3  # pages of history read at most by one look (changed); past them, a fetch says the rest
    _NOT_MAIL = {"DRAFT", "SPAM", "TRASH", "CHAT"}  # a message added there is no mail the Inbox shows

    @staticmethod
    def changed(account: str, state: dict) -> tuple[bool, dict]:
        """Whether anything came or moved in the mailbox since `state` (mailwatch.py): Gmail's history from the
        historyId kept, one small call. Mail added (received or sent, not a draft) says yes; a message read, marked
        unread, archived or put back in the inbox goes into `moves` (its id -> {"read": …} or {"archived": …}), which
        the watcher applies without a fetch. No state yet, or one too old for Gmail (404): yes, and the profile's
        historyId is kept from now on."""
        start = str(state.get("history") or "")
        if not start:
            status, data = _peek(account, f"{GMAIL}/profile")
            if not 200 <= status < 300 or not data.get("historyId"):
                raise Error(f"Gmail did not say where its mailbox stands (status {status}).")
            return True, {"history": str(data["historyId"])}
        added, moves, token, last = False, {}, "", start
        for _ in range(Gmail.HISTORY):
            status, data = _peek(account, f"{GMAIL}/history?startHistoryId={start}&maxResults=100" + (f"&pageToken={token}" if token else ""))
            if status == 404:  # too old: Gmail keeps a week or so of history
                return Gmail.changed(account, {})
            if not 200 <= status < 300:
                raise Error(f"Gmail's history refused (status {status}).")
            last = str(data.get("historyId") or last)
            for h in data.get("history") or []:
                for a in h.get("messagesAdded") or []:
                    if not set((a.get("message") or {}).get("labelIds") or []) & Gmail._NOT_MAIL:
                        added = True
                for kind, on in (("labelsAdded", True), ("labelsRemoved", False)):
                    for x in h.get(kind) or []:
                        mid, labels = str((x.get("message") or {}).get("id") or ""), set(x.get("labelIds") or [])
                        if not mid:
                            continue
                        if "UNREAD" in labels:
                            moves.setdefault(mid, {})["read"] = not on
                        if "INBOX" in labels:
                            moves.setdefault(mid, {})["archived"] = not on
            token = data.get("nextPageToken") or ""
            if not token:
                break
        else:
            added = True  # more than a look reads: a fetch brings the new mail and what is read
        return added, {"history": last, **({"moves": moves} if moves else {})}

    @staticmethod
    def forward(account: str, m: dict, to: list[str], cc: list[str], text: str) -> None:
        _run("GMAIL_FORWARD_MESSAGE", account, {"message_id": m["id"], "recipients": to, "cc": cc, "additional_text": text})

    # Sent and Drafts (mailfolders.py): a page at a time, on the owner's opening of the view, metadata only.

    @staticmethod
    def sent_page(account: str, size: int, token: str = "") -> tuple[list[dict], str]:
        """A page of the mail the owner sent, newest first, without bodies: one call."""
        data = _run("GMAIL_FETCH_EMAILS", account, {"query": "in:sent", "max_results": size, "verbose": False,
                                                    "include_payload": False, **({"page_token": token} if token else {})})
        return [Gmail.read(account, m) for m in _list(data, "messages")], str(data.get("nextPageToken") or "")

    @staticmethod
    def drafts_page(account: str, size: int, token: str = "") -> tuple[list[dict], str]:
        """A page of the drafts, newest first, without bodies: one call. A draft is named by its message here; its
        draft id is asked when the owner opens or discards it (`draft_id`)."""
        data = _run("GMAIL_FETCH_EMAILS", account, {"query": "in:drafts", "max_results": size, "verbose": False,
                                                    "include_payload": False, **({"page_token": token} if token else {})})
        return [Gmail.read(account, m) for m in _list(data, "messages")], str(data.get("nextPageToken") or "")

    @staticmethod
    def draft_whole(account: str, mid: str) -> dict:
        """One draft whole, to edit: its id, who it goes to, its text, whether it answers a conversation (In-Reply-To)
        and its files. Two calls: the drafts' ids, then the draft."""
        did = Gmail.draft_id(account, {"id": mid})
        got = _get(account, f"{GMAIL}/drafts/{did}?format=full")
        m = got.get("message") or {}
        heads = {str(h.get("name", "")).lower(): str(h.get("value") or "") for h in (m.get("payload") or {}).get("headers") or []}
        return {**Gmail.read(account, m), **_whole(m.get("payload") or {}), "did": did, "replies": bool(heads.get("in-reply-to")),
                "bcc": [_who(n, a) for n, a in getaddresses([heads.get("bcc", "")]) if a]}

    @staticmethod
    def keep_new(account: str, did: str, m: dict, send: bool = False) -> str:
        """A new email's draft written again as the owner edited it (`m`: to, cc, bcc, subject, body, attached), and
        sent from there with `send`. Its signature is the mailbox's, as for a reply."""
        raw = Gmail._raw(account, {"images": {}, "attached": [], **m}, None)
        got = Gmail._upload(account, "PUT", f"{GMAIL_UP}/drafts/{did}?uploadType=multipart", {"id": did}, raw)
        did = str((got or {}).get("id") or did)
        if send:
            _json(account, "POST", f"{GMAIL}/drafts/send", {"id": did})
        return did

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
            return [{**Outlook.read(account, m), **_signin((m.get("body") or {}).get("content"))} for m in _list(data, "value", "messages")], data.get("next_page_token") or ""
        return _paged(page)

    @staticmethod
    def recent(account: str, since: datetime, most: int = 10) -> list[dict]:
        """The last few messages received since then, one call: a quick look for a code (codes.py)."""
        data = _run("OUTLOOK_LIST_MESSAGES", account, {
            "folder": "inbox", "top": most, "received_date_time_ge": since.astimezone(timezone.utc).isoformat(timespec="seconds")})
        return [{**Outlook.read(account, m), **_signin((m.get("body") or {}).get("content"))} for m in _list(data, "value", "messages")]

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

    # Gmail's operators Outlook's search (KQL) writes otherwise
    KQL = ((re.compile(r"(?i)\bhas:attachments?\b"), "hasattachments:true"), (re.compile(r"(?i)\bis:unread\b"), "isread:false"),
           (re.compile(r"(?i)\bis:read\b"), "isread:true"))

    @staticmethod
    def search(account: str, query: str, page: str = "") -> tuple[list[dict], str]:
        """Microsoft Graph's `$search` in every folder, one page of FOUND messages without bodies, and the address of the
        next page. Not tried on a live account yet."""
        for pat, kql in Outlook.KQL:
            query = pat.sub(kql, query)
        url = page if page.startswith(GRAPH + "/") else f"{GRAPH}/messages?" + urllib.parse.urlencode({
            "$search": '"' + query.replace('"', "'") + '"', "$top": FOUND,
            "$select": "id,conversationId,subject,from,toRecipients,ccRecipients,receivedDateTime,sentDateTime,"
                       "bodyPreview,isRead,hasAttachments,webLink,categories,isDraft"}, quote_via=urllib.parse.quote)
        data = _json(account, "GET", url)
        return [Outlook.read(account, m) for m in _list(data, "value")], str(data.get("@odata.nextLink") or "")

    @staticmethod
    def found(account: str, conv: str) -> list[dict]:
        """A conversation Swim does not hold, whole, its HTML in (mailsearch.py). Not tried on a live account yet."""
        url = f"{GRAPH}/messages?" + urllib.parse.urlencode({"$filter": f"conversationId eq '{conv.replace(chr(39), '')}'",
                                                               "$top": 50}, quote_via=urllib.parse.quote)
        out = []
        for m in _list(_json(account, "GET", url), "value"):
            b = m.get("body") or {}
            out.append({**Outlook.read(account, m), "html": str(b.get("content") or "") if str(b.get("contentType") or "").lower() == "html" else "",
                        "inline": [], "files": []})
        return out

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
    def archive_many(account: str, convs: list[list[dict]], back: bool = False) -> None:
        """Many conversations moved at once, twenty messages a call. Not tried on a live account yet."""
        Outlook._move(account, [m["id"] for ms in convs for m in ms], "inbox" if back else "archive")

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
    def sender(account: str) -> tuple[str, str]:
        """Outlook fills in the From line itself; its signature lives in the mail app, out of the API's reach: the one
        the owner wrote for the mailbox in Preferences → Mail & calls (mailwrite.py) is used instead."""
        from . import mailwrite
        return "", mailwrite.own_signature(account) or ""

    ATTACH_MAX = 25 * 1024 * 1024  # Exchange Online sends 35 MB by default, base64 included: 25 MiB of files before it
    MIME_ROOM = 3 * 1024 * 1024  # a whole message Graph takes as base64 text, up to 4 MB once encoded
    SMALL = 3 * 1024 * 1024  # under 3 MB a file is added in one call; from 3 MB, by an upload session (Graph)
    CHUNK = 320 * 1024 * 10  # bytes per PUT of an upload session: under Graph's 4 MB, a multiple of 320 KiB

    @staticmethod
    def out(account: str, m: dict, draft: bool, reply: dict | None = None) -> None:
        """An email with files (`m`: to, cc, bcc, subject, body, images, attached), made a draft, its files put on it,
        then sent unless `draft`. A new one is a whole message (mime.py) with its images and the attachments that fit
        in Graph's 4 MB; a `reply` is Graph's reply-all draft (`createReplyAll`), its images attached. The rest of the
        files go onto the draft one by one (`_attach`): nothing is sent until they all are. Not tried on a live account yet."""
        images, attached = dict(m["images"]), list(m["attached"])
        if sum(f.stat().st_size for f in [*images.values(), *attached]) > Outlook.ATTACH_MAX:
            raise Error(f"The files come to more than Outlook sends ({Outlook.ATTACH_MAX // (1024 * 1024)} MB): leave one out, or share it by a link.")
        if reply:
            who = lambda xs: [{"emailAddress": {"address": a}} for _, a in getaddresses([", ".join(xs)]) if a]  # noqa: E731
            text = richtext.plain(m["html"]) if m.get("html") else mime.IMAGE.sub(lambda x: f"[Image: {x[1] or Path(x[2]).name}]", m["body"])
            got = _json(account, "POST", f"{GRAPH}/messages/{reply['id']}/createReplyAll",
                        {"comment": text, "message": {"toRecipients": who(m["to"]), "ccRecipients": who(m["cc"] + m["bcc"])}})
            later = [*images.values(), *attached]
        else:
            inside, later = list(attached), []
            while True:
                raw = mime.build("", m["to"], m["cc"], m["bcc"], m["subject"], m["body"], images, inside,
                                 Outlook.sender(account)[1] if m.get("sig", True) else "", None, m.get("html", ""))
                if len(raw) <= Outlook.MIME_ROOM or not inside:
                    break
                big = max(inside, key=lambda f: f.stat().st_size)
                inside.remove(big)
                later.append(big)
            if len(raw) > Outlook.MIME_ROOM:
                raise Error("The images in the text weigh more than Outlook takes in a message (4 MB): attach them instead.")
            got = _proxy(account, "POST", f"{GRAPH}/messages", base64.b64encode(raw), "text/plain")
        mid = str(got.get("id") or "")
        if not mid:
            raise Error("Outlook gave no id for the draft: look in its drafts.")
        for f in later:
            try:
                Outlook._attach(account, mid, f)
            except (Error, composio.Error, OSError) as exc:
                raise Error(f"{f.name} could not be put on the Outlook draft ({exc}): the draft waits in the drafts without it.") from None
        if not draft:
            _json(account, "POST", f"{GRAPH}/messages/{mid}/send")

    @staticmethod
    def _attach(account: str, mid: str, f: Path) -> None:
        """One file put on a draft. Under 3 MB, in one call; from 3 MB, by an upload session (Graph's way for large files):
        opened through Composio, then the bytes PUT in order to the session's own address, which holds its token."""
        size, kind = f.stat().st_size, mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if size < Outlook.SMALL:
            _json(account, "POST", f"{GRAPH}/messages/{mid}/attachments", {"@odata.type": "#microsoft.graph.fileAttachment",
                  "name": f.name, "contentType": kind, "contentBytes": base64.b64encode(f.read_bytes()).decode()})
            return
        got = _json(account, "POST", f"{GRAPH}/messages/{mid}/attachments/createUploadSession",
                    {"AttachmentItem": {"attachmentType": "file", "name": f.name, "size": size, "contentType": kind}})
        url = str(got.get("uploadUrl") or "")
        if not url.startswith("https://"):
            raise Error("Outlook gave no address to upload the file to.")
        with f.open("rb") as fh:
            start = 0
            while start < size:
                piece = fh.read(Outlook.CHUNK)
                end = start + len(piece) - 1
                req = urllib.request.Request(url, data=piece, method="PUT", headers={
                    "Content-Type": "application/octet-stream", "Content-Length": str(len(piece)), "Content-Range": f"bytes {start}-{end}/{size}"})
                with urllib.request.urlopen(req, timeout=composio.TIMEOUT * 3) as res:
                    res.read()
                start = end + 1

    @staticmethod
    def draft_id(account: str, d: dict) -> str:
        """Outlook names a draft by its message."""
        return d["id"]

    @staticmethod
    def keep_draft(account: str, did: str, m: dict, reply: dict, send: bool = False) -> str:
        """A reply to `reply` kept in the drafts as the owner writes it (`m`: to, cc, body, as plain text): made the
        first time as Graph's reply draft (`createReply`, `createReplyAll` when `m` names more than one), written again
        after, sent from there with `send`. Returns the draft's id. Not tried on a live account yet."""
        who = lambda xs: [{"emailAddress": {"address": a}} for a in xs]
        if not did:
            how = "createReplyAll" if len(m["to"]) + len(m["cc"]) > 1 else "createReply"
            did = str(_json(account, "POST", f"{GRAPH}/messages/{reply['id']}/{how}", {}).get("id") or "")
            if not did:
                raise Error("Outlook gave no id for the draft: look in its drafts.")
        if m.get("html"):  # the writer's (web/mailwriter.js): HTML, the owner's signature and the quote under it
            sig = Outlook.sender(account)[1] if m.get("sig", True) else ""
            body = {"contentType": "HTML", "content": richtext.clean(m["html"]) + (f'<br><div class="signature">{sig}</div>' if sig else "")
                    + (f'<br><div class="gmail_quote">{m["quote"]}</div>' if m.get("quote") else "")}
        else:
            body = {"contentType": "Text", "content": m["body"]}
        _json(account, "PATCH", f"{GRAPH}/messages/{did}", {"toRecipients": who(m["to"]), "ccRecipients": who(m["cc"]),
                                                             "bccRecipients": who(m.get("bcc") or []), "body": body})
        if send:
            _json(account, "POST", f"{GRAPH}/messages/{did}/send")
        return did

    @staticmethod
    def drop_draft(account: str, did: str) -> None:
        _json(account, "DELETE", f"{GRAPH}/messages/{did}")

    @staticmethod
    def changed(account: str, state: dict) -> tuple[bool, dict]:
        """Whether the inbox changed since `state` (mailwatch.py): its counts of messages and of unread ones, one small
        call to Microsoft Graph. They move when mail comes, is read or is moved; no state yet says yes."""
        status, data = _peek(account, f"{GRAPH}/mailFolders/inbox?$select=totalItemCount,unreadItemCount")
        if not 200 <= status < 300:
            raise Error(f"Outlook's inbox refused (status {status}).")
        now = [int(data.get("totalItemCount") or 0), int(data.get("unreadItemCount") or 0)]
        return state.get("inbox") != now, {"inbox": now}

    @staticmethod
    def forward(account: str, m: dict, to: list[str], cc: list[str], text: str) -> None:
        _run("OUTLOOK_FORWARD_MESSAGE", account, {"message_id": m["id"], "to_recipients": to + cc, "comment": text})

    # Sent and Drafts (mailfolders.py). Not tried on a live account yet.
    LISTED = ["id", "conversationId", "subject", "from", "toRecipients", "ccRecipients", "sentDateTime",
              "receivedDateTime", "lastModifiedDateTime", "bodyPreview", "isDraft", "hasAttachments", "webLink"]

    @staticmethod
    def _folder(account: str, folder: str, size: int, token: str) -> tuple[list[dict], str]:
        data = _run("OUTLOOK_LIST_MESSAGES", account, {"folder": folder, "top": size, "select": Outlook.LISTED,
                                                       **({"page_token": token} if token else {})})
        return [Outlook.read(account, m) for m in _list(data, "value", "messages")], str(data.get("next_page_token") or "")

    @staticmethod
    def sent_page(account: str, size: int, token: str = "") -> tuple[list[dict], str]:
        return Outlook._folder(account, "sentitems", size, token)

    @staticmethod
    def drafts_page(account: str, size: int, token: str = "") -> tuple[list[dict], str]:
        return Outlook._folder(account, "drafts", size, token)

    @staticmethod
    def draft_whole(account: str, mid: str) -> dict:
        """One draft whole, to edit. Graph names a draft by its message; whether it answers a conversation is said by
        the conversation Swim holds (mailfolders.open_draft)."""
        m = _json(account, "GET", f"{GRAPH}/messages/{mid}")
        b = m.get("body") or {}
        raw = str(b.get("content") or "")
        html_ = raw if str(b.get("contentType") or "").lower() == "html" else ""
        bcc = [_who((x.get("emailAddress") or {}).get("name", ""), (x.get("emailAddress") or {}).get("address", "")) for x in m.get("bccRecipients") or []]
        return {**Outlook.read(account, m), "html": html_, "text": "" if html_ else raw, "did": mid, "replies": False, "bcc": bcc,
                "files": [{"name": "attachments"}] if m.get("hasAttachments") else []}

    @staticmethod
    def keep_new(account: str, did: str, m: dict, send: bool = False) -> str:
        """A new email's draft written again (`m`: to, cc, bcc, subject, body, attached), its new files put on it, and
        sent from there with `send`."""
        who = lambda xs: [{"emailAddress": {"address": a}} for _, a in getaddresses([", ".join(xs)]) if a]  # noqa: E731
        body, is_html = richtext.rich(m["body"])
        _json(account, "PATCH", f"{GRAPH}/messages/{did}", {"toRecipients": who(m["to"]), "ccRecipients": who(m["cc"]),
              "bccRecipients": who(m["bcc"]), "subject": m["subject"], "body": {"contentType": "HTML" if is_html else "Text", "content": body}})
        for f in m.get("attached") or []:
            Outlook._attach(account, did, f)
        if send:
            _json(account, "POST", f"{GRAPH}/messages/{did}/send")
        return did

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
                "labels": [str(x) for x in m.get("categories") or []] + (["OUTLOOK_OTHER"] if str(m.get("inferenceClassification") or "").lower() == "other" else [])
                + (["DRAFT"] if m.get("isDraft") else []),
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
