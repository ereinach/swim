"""Verification codes: the sign-in codes, one-time passwords and confirmation codes services send by mail (and the sign-in
links, "magic links", copied too, never opened), shown at the
top of Swim whatever workspace is on screen, copied in one click (web/codes.js).

Every mailbox some workspace reads counts, Zero's too: the owner signs in to services for every project, and a code
sent to one mailbox is needed while working in another. No model: a pattern match (`find`) on what a fetch brings
(`take`, from mail.fetch), and on the quick look (`watch`): for WATCH seconds, every EVERY seconds, the last minutes of
each mailbox, one light call each, so a code shows within seconds of the owner asking (the quick bar opens, the
projector's browser lands on a sign-in page) rather than at the next 15-minute fetch.

A code is kept in this process's memory only, LIFE seconds from when its mail came, or until it is copied or dismissed;
never written to disk. Agents never read them (routes/codes.py refuses every agent): a page can steer an agent, and an
agent that reads codes could take over any account that sends one. Standard library only.
"""
from __future__ import annotations

import os
import re
import sys
import threading
import time
from datetime import datetime, timedelta

LIFE = 600  # seconds a code shows after its mail came
WATCH = 180  # seconds the quick look runs once asked
EVERY = 15  # seconds between two quick looks
BACK = 15  # minutes of mail each quick look asks for

# what makes a mail one that sends a code: said somewhere in it
WORDS = re.compile(r"verif|one[- ]?time|\botp\b|passcode|security code|log[- ]?in code|sign[- ]?in code|confirm|authenticat"
                   r"|\b2fa\b|\bmfa\b|two[- ]factor|2[- ]step|access code|your code|code is|is your\b.{0,40}\bcode"
                   r"|code de |votre code|usage unique|código|bestätigungs|sicherheitscode|codice", re.I)
# where the code is: near one of these
ANCHOR = re.compile(r"code|passcode|\botp\b|\bpin\b|código|codice", re.I)
# a mail selling something: its codes are no sign-in's
PROMO = re.compile(r"promo|coupon|discount|% off|\boff\b.{0,10}\border|réduction|rabais|gift card|carte cadeau|referral|parrainage", re.I)
DIGITS = re.compile(r"(?<![\w$€£#/.,:+-])(?<!\d )(\d{3}[ -]\d{3}|\d\d \d\d \d\d|\d{4,8})(?![\w/%€$£-]|[.,:]\d| ?\d| ?[€$£%])")
MIXED = re.compile(r"(?<![\w-])(?=[A-Z0-9-]{6,9}(?![\w-]))(?=[A-Z-]*\d)(?=[\d-]*[A-Z])([A-Z0-9]{3,5}-?[A-Z0-9]{3,5})(?![\w-])")
SECOND = {"co", "com", "org", "net", "gov", "gouv", "ac", "edu", "ne", "or"}  # bank.co.uk is bank's, as bnc.ca is bnc's
NEAR = 160  # characters between the code and its anchor at most

# a sign-in link (a "magic link"): the mail says so, and the button or the line before the address says so too
LINKED = re.compile(r"sign[- ]?in|log[- ]?in|magic link|verify your|confirm your|connexion|connecter|vérifie|confirme", re.I)
BUTTON = re.compile(r"sign[- ]?in|log[- ]?in|magic|verify|confirm|connexion|connecter|vérifier|confirmer|continue|access your", re.I)
NOT_LINK = re.compile(r"unsubscribe|désabonn|privacy|help|support|terms|preferences|report|not you|wasn.?t you|reset", re.I)
_A = re.compile(r"""(?is)<a\b[^>]*?href\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""")
_URL = re.compile(r"https://[^\s<>\"')\]]+")

_lock = threading.Lock()
_codes: dict[str, dict] = {}  # message key -> the code shown
_gone: dict[str, float] = {}  # message key -> when it was copied or dismissed: not shown again
_watch = {"until": 0.0, "running": False}


def _year(s: str) -> bool:
    return len(s) == 4 and 1900 <= int(s) <= 2099


def find(m: dict) -> str:
    """The code a mail sends, as written, or "" when it sends none (or is selling something)."""
    if m.get("list"):  # a mailing list: a newsletter's codes are promotions
        return ""
    subject = str(m.get("subject") or "")
    head = f"{subject}\n{m.get('snippet') or ''}"
    text = " ".join(f"{head}\n{str(m.get('body') or '')[:3000]}".split())
    if not WORDS.search(text) or PROMO.search(head):
        return ""
    anchors = [a.start() for a in ANCHOR.finditer(text)]
    if not anchors:
        return ""
    best, far = "", NEAR + 1
    for rx in (DIGITS, MIXED):
        for c in rx.finditer(text):
            code = c.group(1)
            if rx is DIGITS and _year(code):
                continue
            d = min(abs(a - c.start()) for a in anchors)
            if d < far:
                best, far = code, d
    return best


def links(raw: str) -> str:
    """A body's sign-in link, read before its HTML becomes text (mailboxes.py): the address of the first button that says
    sign in, verify or confirm; in plain text, the first address the words just before it say so of. "" when none."""
    import html as _html
    for href, label in _A.findall(raw or ""):
        href, label = _html.unescape(href.strip()), " ".join(re.sub(r"<[^>]+>", " ", label).split())
        if href.startswith("https://") and BUTTON.search(label) and not NOT_LINK.search(f"{label} {href}"):
            return href
    if "<a" in (raw or "").lower():
        return ""
    for u in _URL.finditer(raw or ""):
        before = (raw or "")[max(0, u.start() - 100):u.start()]
        if BUTTON.search(before) and not NOT_LINK.search(before[-40:] + u.group(0)):
            return u.group(0).rstrip(".,;")
    return ""


def link(m: dict) -> str:
    """The sign-in link a mail sends, or "" (a mailing list's, or one selling something, is none)."""
    if m.get("list"):
        return ""
    head = f"{m.get('subject') or ''}\n{m.get('snippet') or ''}"
    if PROMO.search(head) or not LINKED.search(f"{head}\n{str(m.get('body') or '')[:1500]}"):
        return ""
    return m.get("signin") or links(str(m.get("body") or ""))


def _domain(address: str) -> str:
    """The sender's site: the address's domain without its mail parts (noreply.github.com is github.com)."""
    host = address.rsplit("@", 1)[-1].lower()
    parts = host.split(".")
    keep = 3 if len(parts) >= 3 and parts[-2] in SECOND and len(parts[-1]) == 2 else 2  # bank.co.uk
    return ".".join(parts[-keep:])


def _service(name: str, domain: str) -> str:
    """Who sent it, as the owner knows them: the sender's name, unless it is a machine's ("no-reply")."""
    name = name.strip().strip('"')
    if name and not re.search(r"no.?reply|do.?not.?reply|notification|mailer|^info$|^support$", name, re.I):
        return name
    first = domain.split(".")[0]
    return first[:1].upper() + first[1:]


def take(ms, now: datetime | None = None) -> int:
    """Keep the codes of messages just fetched, those that came in the last LIFE seconds. Returns how many are new."""
    now = now or datetime.now().astimezone()
    new = 0
    for m in ms:
        try:
            when = datetime.fromisoformat(m["date"])
            if when.tzinfo is None:
                when = when.astimezone()
        except (KeyError, TypeError, ValueError):
            continue
        if (now - when).total_seconds() > LIFE or when - now > timedelta(minutes=5):
            continue
        k = m.get("key") or f"{m.get('account', '')}:{m.get('id', '')}"
        if k in _codes or k in _gone:
            continue
        code, kind = find(m), "code"
        if not code:
            code, kind = link(m), "link"
        if not code:
            continue
        sender = m.get("from") or {}
        address = str(sender.get("address") or "")
        domain = _domain(address) if "@" in address else ""
        copy = re.sub(r"[ -]", "", code) if code.replace(" ", "").replace("-", "").isdigit() else code
        with _lock:
            _codes[k] = {"id": k, "kind": kind, "code": code if kind == "code" else "Sign-in link", "copy": copy, "service": _service(str(sender.get("name") or ""), domain),
                         "address": address, "domain": domain, "subject": str(m.get("subject") or "")[:120],
                         "to": str(m.get("account") or ""), "date": when.isoformat(timespec="seconds")}
        new += 1
    return new


def due(now: datetime | None = None) -> list[dict]:
    """The codes to show now, the newest first; those past their LIFE are dropped from memory."""
    now = now or datetime.now().astimezone()
    with _lock:
        for k, c in list(_codes.items()):
            if (now - datetime.fromisoformat(c["date"])).total_seconds() > LIFE:
                del _codes[k]
        cut = time.time() - 2 * LIFE
        for k in [k for k, t in _gone.items() if t < cut]:
            del _gone[k]
        out = [{**c, "left": max(0, round(LIFE - (now - datetime.fromisoformat(c["date"])).total_seconds()))} for c in _codes.values()]
    return sorted(out, key=lambda c: c["date"], reverse=True)


def gone(k: str) -> None:
    """Copied or dismissed: out of memory, never shown again."""
    with _lock:
        _codes.pop(k, None)
        _gone[k] = time.time()


def watching() -> bool:
    return time.monotonic() < _watch["until"]


def _accounts() -> dict[str, str]:
    """Every mailbox some workspace reads, once: account -> service (the web sessions send no codes)."""
    from . import mail, store
    out = {}
    for w in store.workspaces():
        for acc, app in mail.boxes(w).items():
            if app in mail.EMAIL:
                out.setdefault(acc, app)
    return out


def look(now: datetime | None = None) -> int:
    """One quick look at every mailbox: its last BACK minutes, one call each. Returns how many codes are new."""
    from . import mail
    now = now or datetime.now().astimezone()
    new = 0
    for acc, app in _accounts().items():
        try:
            me = mail._me(acc)
            ms = [m for m in mail.SERVICES[app].recent(acc, now - timedelta(minutes=BACK))
                  if m.get("id") and m["from"]["address"] != me]
            new += take([{**m, "key": mail.key(acc, m["id"])} for m in ms], now)
        except Exception as exc:  # a mailbox that refuses: the fetch's health line says so; the others are looked at
            print(f"Codes: {acc} was not looked at: {' '.join(str(exc).split())[:200]}", file=sys.stderr)
    return new


def watch() -> dict:
    """Look for codes for the next WATCH seconds (the owner is signing in somewhere). Asked again, it runs longer."""
    with _lock:
        _watch["until"] = time.monotonic() + WATCH
        start = not _watch["running"] and "PYTEST_CURRENT_TEST" not in os.environ
        if start:
            _watch["running"] = True
    if start:
        def run() -> None:
            try:
                while watching():
                    look()
                    time.sleep(EVERY)
            finally:
                _watch["running"] = False
        threading.Thread(target=run, daemon=True, name="codes-watch").start()
    return {"watching": True}
