"""The `connect` block: an agent asks, in its reply, for an outside service its workspace does not have, and the
owner connects it there with a click instead of going to Settings.

    ```connect
    - railway | to deploy the API and read its logs
    - app:slack | to post the release note
    ```

One line per thing: its id, then why. Whatever the kind, the card is the same, one entry of `KINDS` each:

    cli       a command-line tool (clis.py): the owner pastes a token, kept as the workspace's own key
    service   an MCP server of the catalog (catalog.py): added if it is not, then ticked for this workspace
    app       an account through Composio: one the owner has is ticked here, else its sign-in page opens and
              the account is this workspace's own

An id is looked for in that order; `cli:`, `mcp:` or `app:` before it says which (Supabase is a tool and a
server). The block is kept on the message as `connect`, ids and reasons only: what is connected is asked when the
card is drawn (`status`), so it never goes stale. `do` is the owner's click, never an agent's.
"""
from __future__ import annotations

import re

from . import access, catalog, clis, composio, settings, store

CONNECT_RE = re.compile(r"```connect[ \t]*\n(.*?)```", re.S)
PREFIX = {"cli": "cli", "mcp": "service", "service": "service", "app": "app"}


def parse(text: str) -> tuple[str, list[dict] | None]:
    """(text without the blocks, the things asked for), None when there is none."""
    items, seen = [], set()
    for block in CONNECT_RE.findall(text):
        for line in block.splitlines():
            line = line.strip().lstrip("-").strip()
            if not line:
                continue
            thing, _, why = line.partition("|")
            thing = thing.strip().strip("`").lower()
            if re.fullmatch(r"([a-z]+:)?[a-z0-9_-]{1,60}", thing) and thing not in seen:
                seen.add(thing)
                items.append({"id": thing, "why": " ".join(why.split())[:300]})
    if not items:
        return text, None
    return CONNECT_RE.sub("", text).strip(), items[:12]


def _kind(thing: str) -> tuple[str, str]:
    """(kind, id) of what a line names."""
    head, _, rest = thing.partition(":")
    if rest:
        if head not in PREFIX:
            raise ValueError(f"{thing}: say cli:, mcp: or app: before the name")
        return PREFIX[head], rest
    if any(c["id"] == thing for c in clis.tools()):
        return "cli", thing
    if any(s["id"] == thing for s in catalog.services()):
        return "service", thing
    return "app", thing


def _conn(sid: str) -> dict | None:
    return next((c for c in settings.connections() if c.get("service") == sid), None)


def _service(ws: dict, sid: str) -> dict:
    s = next((x for x in catalog.public() if x["id"] == sid), None)
    if not s:
        raise ValueError(f"no such service in the catalog: {sid}")
    conn = _conn(sid)
    return {"kind": "service", "id": sid, "name": s["name"], "icon": s.get("icon") or sid, "about": s["about"],
            "connected": bool(conn) and conn["id"] in access.held(ws, "connection"), "added": bool(conn),
            "routes": [{"via": r["via"], "need": r["need"], "missing": r["missing"], "note": r.get("note", ""), "docs": r.get("docs", "")}
                       for r in s["routes"]]}


def _accounts(app: str) -> list[dict]:
    return [a for a in access.accounts()["accounts"] if a["app"] == app and not a.get("web")]


def _app(ws: dict, app: str) -> dict:
    mine, on = _accounts(app), set(access.held(ws, "account"))
    free = [a for a in mine if a["id"] not in on and a.get("status") == "ACTIVE" and a["home"] in (access.ZERO, ws["id"])
            and not a.get("personal")]
    return {"kind": "app", "id": app, "name": app.replace("_", " ").replace("-", " ").title(), "icon": app, "about": "",
            "connected": any(a["id"] in on and a.get("status") == "ACTIVE" for a in mine),
            "ready": composio.public()["key"],  # Composio's key is saved: an account can be connected
            "accounts": [{"id": a["id"], "label": a.get("alias") or a.get("name") or a["id"]} for a in free]}


def status(wid: str, things: list[str]) -> list[dict]:
    """Each thing as the workspace has it now. One that cannot be read says why (`error`) and stays in the list."""
    ws, out = store.workspace(wid), []
    for thing in things:
        try:
            kind, i = _kind(thing)
            one = clis.status(ws, clis.get(i)) if kind == "cli" else _service(ws, i) if kind == "service" else _app(ws, i)
        except (ValueError, KeyError) as exc:
            one = {"kind": "", "id": thing, "name": thing, "connected": False, "error": str(exc.args[0] if exc.args else exc)}
        out.append({**one, "ask": thing})
    return out


def do(wid: str, thing: str, key: str = "", value: str = "", route: int = 0, keys: dict | None = None, account: str = "") -> dict:
    """The owner's click on one thing. Returns its status after it, with `url` when a sign-in page is to be opened."""
    kind, i = _kind(thing)
    url = ""
    if kind == "cli":
        clis.connect(wid, i, key or clis.get(i)["keys"][0]["name"], value)
    elif kind == "service":
        conn = _conn(i) or catalog.add(i, route, keys or {})["connection"]
        access.grant(wid, "connection", [conn["id"]], True)
    elif account:  # an account the owner has already: ticked here
        if account not in {a["id"] for a in _accounts(i)}:
            raise ValueError("no such account of this app")
        access.grant(wid, "account", [account], True)
    else:  # a new one, this workspace's own: its sign-in page
        url = composio.connect(i, home=wid)["url"]
    return {**status(wid, [thing])[0], "url": url}


PROMPT = """- When the work needs an outside service this workspace does not have (a command-line tool, an MCP server, an account on an app), do not stop at saying so and never work around it: put a connect block in your reply, one line per thing, `- id | why you need it`. Swim shows each with a button: the owner pastes a token or signs in right there, in the thread, and it is then this workspace's. The id is a command-line tool's ({clis}), a server's of the catalog ({services}…), or an app's name as Composio writes it (`slack`, `notion`, `googlecalendar`); write `cli:`, `mcp:` or `app:` before it when a name is both. Once everything asked for is connected Swim tells you in a message, and it works from that turn on: carry on then.
```connect
- railway | to deploy the API and read its logs
```"""


def prompt() -> str:
    """The line of "How to reply" that teaches the block."""
    return PROMPT.format(clis=", ".join(f"`{c['id']}`" for c in clis.tools()),
                         services=", ".join(f"`{s['id']}`" for s in [x for x in catalog.services() if not x.get("google_api")][:6]))  # Google's accounts go through Composio: an app
