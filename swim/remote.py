"""Remote mode: Swim on an always-on machine, reached from the owner's other devices (private/docs/HOSTING.md).

By default the server binds 127.0.0.1, and what reaches it is this computer's. A request is **local** when it
comes from this computer (loopback), names it (Host 127.0.0.1 or localhost) and went through no proxy. Every
other request is **from the network** (through Tailscale Serve, or a direct bind asked with `SWIM_BIND`), and is
the owner's only when it shows one of:

- the owner token, kept in `$SWIM_HOME/token`: `swim token` prints a link that sets it as a cookie, and the
  desktop window sends it as `Authorization: Bearer <token>`;
- behind Tailscale Serve, which runs on this machine (so the request comes from loopback), a `Tailscale-User-Login`
  listed in `SWIM_OWNERS` (comma separated). Serve sets that header itself and drops any the client sent.

A request from the network that shows neither is refused, badge or not: an agent always calls from this machine.
Standard library only.
"""
from __future__ import annotations

import hmac
import os
import secrets
from pathlib import Path

LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}  # "testclient": the tests' own client
LOCAL_NAMES = {"127.0.0.1", "localhost", "testserver", "[::1]"}
PROXIED = ("x-forwarded-for", "x-forwarded-host", "forwarded", "tailscale-user-login", "tailscale-funnel-request")
COOKIE = "swim_token"


def bind() -> str:
    """The address the server listens on: 127.0.0.1 unless the owner asked for another (`SWIM_BIND`)."""
    return os.environ.get("SWIM_BIND", "").strip() or "127.0.0.1"


def owners() -> set[str]:
    return {x.strip().lower() for x in os.environ.get("SWIM_OWNERS", "").split(",") if x.strip()}


def _file() -> Path:
    return Path(os.environ.get("SWIM_HOME", "~/.swim")).expanduser() / "token"


def token(make: bool = True) -> str:
    """The owner token, made the first time it is asked for. Only the owner's account can read its file."""
    path = _file()
    try:
        text = path.read_text().strip()
        if text:
            return text
    except OSError:
        pass
    if not make:
        return ""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text + "\n")
    return text


def host_of(headers) -> str:
    """The name a request asked for, without its port: `[::1]:4747` gives `[::1]`."""
    host = headers.get("host", "")
    return host.split("]")[0] + "]" if host.startswith("[") else host.rsplit(":", 1)[0]


def is_local(client: str, headers) -> bool:
    """This computer asking for itself: loopback, a local name, and no proxy in between."""
    return client in LOOPBACK and host_of(headers) in LOCAL_NAMES and not any(headers.get(h) for h in PROXIED)


def shown_token(headers, cookies) -> str:
    auth = headers.get("authorization", "")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else cookies.get(COOKIE, "")


def good(text: str) -> bool:
    kept = token(make=False)
    return bool(text and kept) and hmac.compare_digest(text.encode(), kept.encode())


def owner(client: str, headers, cookies) -> bool:
    """Whether a request is the owner's: local, or showing the token, or Tailscale's word for a listed login."""
    if is_local(client, headers):
        return True
    if good(shown_token(headers, cookies)):
        return True
    login = (headers.get("tailscale-user-login") or "").strip().lower()
    return bool(login) and client in LOOPBACK and login in owners()


def secure(headers, scheme: str) -> bool:
    return scheme == "https" or headers.get("x-forwarded-proto", "") == "https"


def link(base: str = "") -> str:
    """The sign-in link `swim token` prints: opened once in a browser, it leaves the token as a cookie."""
    base = (base or os.environ.get("SWIM_URL_PUBLIC", "") or f"http://127.0.0.1:{os.environ.get('SWIM_PORT', '4747')}").rstrip("/")
    return f"{base}/?token={token()}"


REFUSED = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Swim</title><body style="font:15px system-ui;max-width:32em;margin:15vh auto;padding:0 1em;line-height:1.5">
<h1 style="font-weight:600">This Swim is not yours yet</h1>
<p>It runs on another machine. On that machine, run <code>swim token</code> and open the link it prints here once:
this browser then keeps the key. Behind Tailscale Serve, list your Tailscale login in <code>SWIM_OWNERS</code> instead.</p>
</body>"""
