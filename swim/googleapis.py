"""Google APIs: which ones the owner's own Google Cloud project has enabled.

The owner brings their own OAuth client (GOOGLE_OAUTH_CLIENT_ID and _SECRET, the keys the Google entries of the
catalog already take). They sign in once to it, read only, and Swim asks the Service Usage API which APIs the
project has enabled (`refresh`). `matched` sets that list against the catalog: an entry whose `google_api` is
enabled can be added, one whose API is not shows how to enable it, an enabled API no entry names is listed.
The token is kept in `$SWIM_HOME/google.json`, readable by Swim's user only. Standard library only.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from . import settings, store

SCOPE = "https://www.googleapis.com/auth/cloud-platform.read-only"
AUTH, TOKEN = "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token"
USAGE = "https://serviceusage.googleapis.com/v1/projects/{p}/services"
ID, SECRET = "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET"
_pending: dict[str, dict] = {}   # sign-ins begun and not finished, by state


def _path():
    return store.home() / "google.json"


def _read() -> dict:
    try:
        import json as _j
        return _j.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def client() -> tuple[str, str]:
    """The OAuth client the owner saved under Keys, or ("", "")."""
    have = settings.global_values()
    return have.get(ID, ""), have.get(SECRET, "")


def project(client_id: str) -> str:
    """The project number: what comes before the first dash of a client ID."""
    head = client_id.split("-", 1)[0]
    return head if head.isdigit() else ""


def _call(url: str, data: dict | None = None, headers: dict | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read().decode("utf-8")).get("error")
            why = why.get("message") if isinstance(why, dict) else why
        except (ValueError, AttributeError):
            why = ""
        raise ValueError(f"Google answered {e.code}: {why or e.reason}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ValueError(f"Google could not be reached: {e}") from None


def begin(redirect: str) -> str:
    """The Google sign-in page to open: PKCE, and the redirect back to this server."""
    cid, secret = client()
    if not cid or not secret:
        raise ValueError(f"save {ID} and {SECRET} under Keys first (adding Google Drive in the catalog does it)")
    verifier = secrets.token_urlsafe(48)
    state = secrets.token_urlsafe(16)
    _pending.clear()
    _pending[state] = {"verifier": verifier, "redirect": redirect, "at": time.time()}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return AUTH + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})


def finish(state: str, code: str) -> dict:
    """Google sent the owner back with a code: trade it for a token and read the project's APIs."""
    ask = _pending.pop(state, None)
    if not ask or time.time() - ask["at"] > 600:
        raise ValueError("this sign-in is not one Swim began, or it took too long: start it again")
    cid, secret = client()
    got = _call(TOKEN, {"client_id": cid, "client_secret": secret, "code": code, "code_verifier": ask["verifier"],
                        "redirect_uri": ask["redirect"], "grant_type": "authorization_code"})
    if not got.get("refresh_token"):
        raise ValueError("Google gave no refresh token: remove Swim's access at myaccount.google.com/permissions and try again")
    _save({"refresh_token": got["refresh_token"], "client": cid})
    return refresh()


def _token() -> str:
    saved = _read()
    cid, secret = client()
    if not saved.get("refresh_token"):
        raise ValueError("not signed in to Google")
    if saved.get("client") != cid:
        raise ValueError("the OAuth client changed: sign in again")
    return _call(TOKEN, {"client_id": cid, "client_secret": secret, "refresh_token": saved["refresh_token"],
                         "grant_type": "refresh_token"})["access_token"]


def refresh() -> dict:
    """Ask Google which APIs the project has enabled, and keep the answer."""
    cid, _ = client()
    number = project(cid)
    if not number:
        raise ValueError("the client ID does not start with a project number")
    token = _token()
    names, page = [], ""
    while True:
        q = {"filter": "state:ENABLED", "pageSize": 200, **({"pageToken": page} if page else {})}
        got = _call(USAGE.format(p=number) + "?" + urllib.parse.urlencode(q),
                    headers={"Authorization": "Bearer " + token, "x-goog-user-project": number})
        for s in got.get("services", []):
            names.append({"name": s.get("config", {}).get("name") or s.get("name", "").rsplit("/", 1)[-1],
                          "title": s.get("config", {}).get("title", "")})
        page = got.get("nextPageToken", "")
        if not page:
            break
    saved = _read()
    saved.update({"project": number, "enabled": sorted(names, key=lambda x: x["name"]), "read": time.strftime("%Y-%m-%dT%H:%M:%S")})
    _save(saved)
    return status()


def disconnect() -> None:
    try:
        _path().unlink()
    except OSError:
        pass


def status() -> dict:
    saved = _read()
    cid, secret = client()
    return {"client": bool(cid and secret), "project": project(cid), "connected": bool(saved.get("refresh_token")),
            "enabled": saved.get("enabled", []), "read": saved.get("read", "")}


def matched(catalog: list[dict], enabled: list[dict]) -> dict:
    """The enabled APIs against the catalog: each entry with a `google_api` is "on" (enabled) or "off";
    `other` is every enabled API no entry names."""
    on = {e["name"] for e in enabled}
    entries = {s["id"]: ("on" if s["google_api"] in on else "off") for s in catalog if s.get("google_api")}
    named = {s["google_api"] for s in catalog if s.get("google_api")}
    return {"entries": entries, "other": [e for e in enabled if e["name"] not in named]}
