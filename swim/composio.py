"""Apps: the owner's accounts on outside services, reached through Composio.

Set up once, switched on per workspace, like shared variables:

    Settings      the Composio key (the global key `COMPOSIO_API_KEY`) and the accounts connected
                  under it: a mailbox, a Slack, a shop. Connecting one is a sign-in on the
                  service's own page, opened from Settings.
    Preferences   a workspace ticks the accounts its agents may act on (`accounts` in
                  workspace.json, a list of account ids, written by access.py). A new account is
                  ticked once, in Zero; one connected from a workspace is that workspace's own.

An agent never gets the key, nor the whole set. When a thread's turn starts, Swim opens a
Composio session limited to the accounts ticked in its workspace, and starts the agent with that
session's MCP server (`composio`). The session cannot connect or remove accounts and has no
remote sandbox, so every action is one tool call that goes through Swim's approvals (gate.py).
A thread keeps its session for as long as its workspace's accounts stay the same.

Standard library only. The last listing of accounts is kept in `$SWIM_HOME/accounts.json`,
so pages are drawn without a call to Composio.
"""
from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import settings, store

API = "https://backend.composio.dev/api/v3.1"
SERVER = "composio"  # the session's name in an agent's run: its tools are mcp__composio__*
USER = "owner"  # Composio files accounts under a user id; Swim has one owner
TIMEOUT = 20
PENDING = ("INITIALIZING", "INITIATED")  # a sign-in that was started and not finished


class Error(ValueError):
    """Composio said no, or could not be reached. The message is written for the owner; `status` is the HTTP one."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class Offline(Error):
    """Composio could not be reached at all: the network, not the account."""


def _key() -> str:
    key = settings._read_keys(settings._global_secrets()).get(settings.APPS_KEY, "")
    if not key:
        raise Error("No Composio key yet. Save it in Settings, under Apps.")
    return key


def _call(method: str, path: str, body: dict | None = None, query: dict | None = None) -> dict:
    url = API + path + ("?" + urllib.parse.urlencode(query) if query else "")
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"x-api-key": _key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            return json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            err = json.loads(exc.read()).get("error") or {}
            detail = err.get("message") or err.get("slug") or ""
        except (ValueError, AttributeError):
            detail = ""
        if exc.code == 401 and _key().startswith("ck_"):  # the key of Composio Connect, one MCP address, not the API
            raise Error("This Composio key begins with ck_: it is a Connect key, for one MCP address. Swim needs the "
                        "project API key, which begins with ak_ (Composio, your project, Settings, API Keys). Remove "
                        f"{settings.APPS_KEY} under Keys, then save the new one under Apps.", exc.code) from None
        raise Error(f"Composio refused ({exc.code})" + (f": {detail}" if detail else "."), exc.code) from None
    except OSError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, socket.gaierror):  # no DNS: this computer is offline, or the network is down
            raise Offline("Composio could not be reached: this computer seems offline. Swim tries again in a minute.") from None
        raise Offline(f"Composio could not be reached: {exc}") from None
    except ValueError:
        raise Error("Composio answered something that is not JSON.") from None


def execute(slug: str, account: str, arguments: dict) -> dict:
    """Run one tool on one account, from Swim itself (no agent, no model): what the tool answers."""
    got = _call("POST", f"/tools/execute/{slug}", {"connected_account_id": account, "user_id": user(), "arguments": arguments})
    if not got.get("successful", True):
        raise Error(f"{slug} failed: {got.get('error') or 'no reason given'}")
    return got.get("data") or {}


# ------------------------------------------------------------- the accounts

def _path() -> Path:
    return store.home() / "accounts.json"


def user() -> str:
    return (store._load_config().get("composio") or {}).get("user") or USER


def set_user(name: str) -> dict:
    """The Composio user id the accounts are filed under. Change it to reach accounts connected elsewhere."""
    name = name.strip()
    if not re.fullmatch(r"[\w.@:-]{1,100}", name):
        raise ValueError("a user id is letters, digits and . _ - @, without spaces")
    with store.lock:
        cfg = store._load_config()
        cfg["composio"] = {**(cfg.get("composio") or {}), "user": name}
        store.write_json(store._config_path(), cfg)
    return public()


def _account(item: dict) -> dict:
    """What Swim keeps of an account. Composio's answer also carries its tokens: they stay there."""
    val = (item.get("state") or {}).get("val")
    shown = val.get("displayName") if isinstance(val, dict) else ""
    return {"id": str(item.get("id") or ""), "app": str((item.get("toolkit") or {}).get("slug") or ""),
            "alias": str(item.get("alias") or ""),  # the owner's label: "work"
            "name": str(shown or ""),  # what the service calls the account: its address
            "status": "DISABLED" if item.get("is_disabled") else str(item.get("status") or ""),
            "made": str(item.get("created_at") or ""),  # tells apart two accounts with no name, such as sign-ins never finished
            "why": str(item.get("status_reason") or "")}  # why it is not active: "Connection expired before authorization was started"


# Apps whose listing carries no address, and the read-only call that tells whose account it is:
# app -> (tool, arguments, where the address is in the answer).
WHOSE = {"googledrive": ("GOOGLEDRIVE_GET_ABOUT", {"fields": "user"}, ("user", "emailAddress")),
         "googlecalendar": ("GOOGLECALENDAR_GET_CALENDAR", {"calendar_id": "primary"}, ("calendar_data", "id"))}


def _whose(account: dict) -> str:
    """The address an account is signed in as, for an app that does not list it; "" when it cannot be told."""
    if account["app"] not in WHOSE:
        return ""
    slug, args, path = WHOSE[account["app"]]
    try:
        got = execute(slug, account["id"], args)
        for key in path:
            got = got.get(key) if isinstance(got, dict) else None
    except (Error, Offline):
        return ""
    return got if isinstance(got, str) and "@" in got else ""


def refresh() -> dict:
    """Ask Composio which accounts are connected, and keep the listing."""
    who, items, cursor = user(), [], ""
    for _ in range(20):
        page = _call("GET", "/connected_accounts", query={"user_ids": who, "limit": 100, **({"cursor": cursor} if cursor else {})})
        items += page.get("items") or []
        cursor = page.get("next_cursor") or ""
        if not cursor:
            break
    accounts = [a for a in map(_account, items) if a["id"] and a["app"] and a["status"] not in PENDING]
    kept = store.read_json(_path()) or {}
    known = {a["id"]: a["name"] for a in kept.get("accounts") or [] if a.get("name")}
    for a in accounts:  # the address Composio does not list, asked of the service once, then kept
        a["name"] = a["name"] or known.get(a["id"]) or (_whose(a) if a["status"] == "ACTIVE" else "")
    accounts.sort(key=lambda a: (a["app"], a["alias"] or a["name"], a["id"]))
    homes, claims = _claimed(kept, accounts)
    offered = _offer(kept.get("offered"), [a["id"] for a in accounts if a["status"] == "ACTIVE"], homes)
    store.write_json(_path(), {"seen": store.now(), "user": who, "accounts": accounts, "offered": offered,
                               "homes": homes, "claims": claims})
    return public()


def _offer(before: list[str] | None, ids: list[str], homes: dict) -> list[str]:
    """An account seen for the first time is ticked once: in the workspace it was connected from, or in Zero.
    `offered` remembers the ones that were, so one the owner unticks stays off. The first listing that keeps it
    only takes note: what was there before is left as it was."""
    if before is None:
        return ids
    new = [i for i in ids if i not in before]
    for wid in {homes.get(i) or "zero" for i in new}:
        try:
            have = store.workspace(wid).get("accounts") or []
        except KeyError:  # the workspace it was connected from is gone
            continue
        mine = [i for i in new if (homes.get(i) or "zero") == wid and i not in have]
        if mine:
            store.update_workspace(wid, {"accounts": have + mine})
    return before + new


CLAIM = 3600  # seconds a sign-in started from a workspace waits for its account


def _claimed(kept: dict, accounts: list[dict]) -> tuple[dict, list]:
    """Whose each account is: `homes`, account id -> the workspace it was connected from (none: Zero's, shared).
    A sign-in started from a workspace leaves a claim; the account it makes is that workspace's: by the id
    Composio gave when it did, else the first new account of that app seen within the hour."""
    homes = {i: w for i, w in (kept.get("homes") or {}).items() if any(a["id"] == i for a in accounts)}
    known, claims, now = set(kept.get("offered") or []) | set(homes), [], datetime.now(timezone.utc)
    for c in kept.get("claims") or []:
        got = next((a for a in accounts if a["id"] not in known and (a["id"] == c.get("id") or (
            not c.get("id") and a["app"] == c["app"] and (not c.get("alias") or a["alias"] == c["alias"])))), None)
        if got:
            homes[got["id"]] = c["home"]
            known.add(got["id"])
        elif (now - datetime.fromisoformat(c["at"])).total_seconds() < CLAIM:
            claims.append(c)
    return homes, claims


def homes() -> dict:
    """Account id -> the workspace it was connected from and belongs to. One not there is Zero's, shared by ticks."""
    return dict((store.read_json(_path()) or {}).get("homes") or {})


def public() -> dict:
    """What Settings and Preferences show. No call to Composio, and never the key."""
    seen, who = store.read_json(_path()) or {}, user()
    has = settings.APPS_KEY in settings._read_keys(settings._global_secrets())
    mine = has and seen.get("user") == who  # a listing made for another user id is not this one's
    return {"key": has, "user": who, "accounts": seen.get("accounts", []) if mine else [],
            "seen": seen.get("seen", "") if mine else ""}


def connect(app: str, name: str = "", home: str = "") -> dict:
    """Start connecting an account: the address of the service's sign-in page, for the owner to open.

    `name` tells two accounts of one app apart ("work", "personal"). `home` is the workspace it is connected
    from, when not Settings: the account is then that workspace's own, and no other may tick it (access.py).
    """
    app, name = app.strip().lower(), name.strip()
    if home in ("", "zero"):
        home = ""
    else:
        store.workspace(home)  # KeyError when there is no such workspace
    if not re.fullmatch(r"[a-z0-9_-]{1,60}", app):
        raise ValueError("name the app as Composio does, in one word: gmail, googlecalendar, slack")
    setup = {"user_id": user(), "toolkits": {"enable": [app]}, "manage_connections": {"enable": False},
             "workbench": {"enable": False}}
    if any(a["app"] == app for a in public()["accounts"]):  # one more account of an app that has one
        setup["multi_account"] = {"enable": True}
    sid = _call("POST", "/tool_router/session", setup)["session_id"]
    link = _call("POST", f"/tool_router/session/{sid}/link", {"toolkit": app, **({"alias": name} if name else {})})
    if home:
        with store.lock:
            kept = store.read_json(_path()) or {}
            claim = {"home": home, "app": app, "alias": name, "id": str(link.get("connected_account_id") or ""),
                     "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            store.write_json(_path(), {**kept, "claims": [*(kept.get("claims") or []), claim]})
    return {"url": link["redirect_url"]}


def _one(cid: str) -> str:
    if not re.fullmatch(r"ca_[\w-]{1,60}", cid):
        raise ValueError("not an account id")
    return cid


def reconnect(cid: str) -> dict:
    """Sign in to one account again, where it is (it keeps its id and its ticks): the sign-in page, for the owner to open."""
    got = _call("POST", f"/connected_accounts/{_one(cid)}/refresh", {})
    if not got.get("redirect_url"):  # refreshed on Composio's side, nothing to sign in to
        return {"url": "", **refresh()}
    return {"url": str(got["redirect_url"])}


def rename(cid: str, alias: str) -> dict:
    """Give one account the owner's label ("work", "personal"), or none. Agents name the account by it."""
    alias = alias.strip()
    if len(alias) > 40 or not re.fullmatch(r"[^\x00-\x1f]*", alias):
        raise ValueError("a label is one line of 40 characters at most")
    _call("PATCH", f"/connected_accounts/{_one(cid)}", {"alias": alias})  # "" takes the label off
    return refresh()


def remove(cid: str) -> dict:
    """Delete one account at Composio, such as a sign-in that was never finished."""
    _call("DELETE", f"/connected_accounts/{_one(cid)}")
    return refresh()


# ------------------------------------------------------------- the catalogue
# Every service Composio can connect, for Settings to complete the app's name as it is typed.
# Kept in `$SWIM_HOME/toolkits.json` and asked again once a day.

DAY = 86400


def toolkits() -> list[dict]:
    """The services an account can be connected on: slug, name and logo, by name."""
    path = store.home() / "toolkits.json"
    kept = store.read_json(path) or {}
    try:
        fresh = kept.get("seen") and (datetime.now(timezone.utc) - datetime.fromisoformat(kept["seen"])).total_seconds() < DAY
    except ValueError:
        fresh = False
    if fresh:
        return kept.get("apps", [])
    try:
        items, cursor = [], ""
        for _ in range(20):
            page = _call("GET", "/toolkits", query={"limit": 1000, **({"cursor": cursor} if cursor else {})})
            items += page.get("items") or []
            cursor = page.get("next_cursor") or ""
            if not cursor:
                break
    except Error:
        return kept.get("apps", [])  # offline or no key yet: the last listing, if any
    apps = [{"slug": str(t["slug"]), "name": str(t.get("name") or t["slug"]), "logo": str((t.get("meta") or {}).get("logo") or "")}
            for t in items if t.get("slug") and not t.get("no_auth")]  # one with no sign-in has no account to connect
    apps.sort(key=lambda a: a["name"].lower())
    store.write_json(path, {"seen": datetime.now(timezone.utc).isoformat(timespec="seconds"), "apps": apps})
    return apps


# ---------------------------------------------------- what a workspace reaches

def scope(ws: dict) -> dict:
    """The accounts ticked in this workspace that are connected and working, by app: {"gmail": ["ca_1"]}."""
    on, by = set(ws.get("accounts") or []), {}
    for a in public()["accounts"]:
        if a["id"] in on and a["status"] == "ACTIVE":
            by.setdefault(a["app"], []).append(a["id"])
    return {app: ids[:10] for app, ids in by.items()}  # Composio takes ten accounts of one app at most


def session(ws: dict, have: dict | None = None) -> dict | None:
    """The Composio session a thread of this workspace works with, or None when the workspace has no app.

    `have` is the session the thread already has. It is kept while the workspace's accounts are the same.
    """
    want, who = scope(store.inherited(ws)), user()  # a project reaches the accounts of the workspace it is in
    if not want:
        return None
    _key()  # no key, no apps: say so rather than start on a session nobody can open
    if have and have.get("scope") == want and have.get("user") == who and have.get("url"):
        return have
    body = {"user_id": who, "toolkits": {"enable": sorted(want)}, "connected_accounts": want,
            "manage_connections": {"enable": False},  # the owner connects and removes accounts, in Settings
            "workbench": {"enable": False}}  # code run on Composio's side would act without Swim's approvals
    most = max(len(ids) for ids in want.values())
    if most > 1:  # two mailboxes: the agent says which one on every call
        body["multi_account"] = {"enable": True, "max_accounts_per_toolkit": most, "require_explicit_selection": True}
    made = _call("POST", "/tool_router/session", body)
    url = str((made.get("mcp") or {}).get("url") or "")
    if urllib.parse.urlsplit(url)[:2] != urllib.parse.urlsplit(API)[:2]:  # the key only ever goes to Composio
        raise Error("Composio answered with an address that is not its own.")
    return {"id": made.get("session_id"), "url": url, "scope": want, "user": who}


def server(sess: dict) -> dict:
    """The MCP server an agent's run is started with. It carries the key: keep it in the run's private file."""
    return {"type": "http", "url": sess["url"], "headers": {"x-api-key": _key()}}


def prompt(sess: dict | None, error: str = "") -> str:
    """What an agent is told about apps: the accounts it can act on, and that there is no other."""
    if error:
        return ("\n## Apps\nThis workspace has outside accounts switched on, but they could not be opened for this turn: "
                f"{error}\nIf the owner asks for something that needs them, say so.\n")
    if not sess:
        return ""
    known = {a["id"]: a for a in public()["accounts"]}

    def one(cid: str) -> str:  # "work (me@work.com)": the name a call takes, then whose account it is
        a = known.get(cid) or {}
        return (a.get("alias") or cid) + (f" ({a['name']})" if a.get("name") else "")
    lines = "\n".join(f"- {app}: " + ", ".join(map(one, ids)) for app, ids in sorted(sess["scope"].items()))
    return f"""
## Apps
You can act on these outside accounts of the owner, through the `{SERVER}` tools (search for the tool you need, then execute it):
{lines}
- When an app has several accounts, say which one on every call, by the name written before the brackets.
- These accounts serve all the owner's projects, not this one: read and send, never organize them (archive, label, move, mark, delete) unless the owner asks for that very change.
- No other app or account is within reach from this workspace. If you need one, ask for it with a connect block.
"""
