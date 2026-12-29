"""The catalog: the services an agent can reach, and how, so the owner adds one in a click.

The services are data, in `catalog.json` beside this file: one entry each, with its routes, the
first one offered first. A route is one of

    remote     a remote MCP server: `url`, and `key`, the global key sent as a bearer token
               (`shell`: the key is kept out of the agents' shell, and the read-only key named there given, shellkeys.py)
    local      a local MCP server: `command` and `args`, `keys` passed to it as environment
               variables, and `requires`, other programs it needs (gcloud)

Adding a service makes a connection (settings.py). An account the owner signs in to through Composio is
not a route: Settings connects it under Apps, the one place for those. Changing how a service is reached
is editing its entry. Standard library only.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import settings


def services() -> list[dict]:
    return json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))["services"]


def _service(sid: str) -> dict:
    for s in services():
        if s["id"] == sid:
            return s
    raise ValueError("no such service in the catalog")


def _keys(route: dict) -> list[str]:
    return [route["key"]] if route.get("key") else list(route.get("keys", []))


def public() -> list[dict]:
    """The catalog as Settings shows it: for each route, the keys it still needs and the programs
    this computer lacks."""
    have = {k["name"] for k in settings.keys()}
    out = []
    for s in services():
        routes = [{**r, "need": [k for k in _keys(r) if k not in have],
                   "missing": settings.missing(r, r.get("requires", [])) if r["via"] == "local" else []}
                  for r in s["routes"]]
        out.append({**s, "routes": routes})
    return out


def add(sid: str, route: int = 0, values: dict | None = None) -> dict:
    """Add a service by one of its routes. `values` are the keys it needs, saved as global keys first.

    Returns {"connection": …}.
    """
    s = _service(sid)
    if not 0 <= route < len(s["routes"]):
        raise ValueError("no such route for this service")
    r = s["routes"][route]
    for name, value in (values or {}).items():
        if name in _keys(r) and str(value).strip():
            settings.set_key(name, str(value))
    have = {k["name"] for k in settings.keys()}
    need = [k for k in _keys(r) if k not in have]
    if need:
        raise ValueError(f"{s['name']} needs {', '.join(need)}")
    if r["via"] == "remote":
        conn = settings.add_connection(s["name"], url=r["url"], key=r.get("key", ""), service=sid)
    else:
        conn = settings.add_connection(s["name"], command=r["command"], args=r.get("args", []),
                                       keys=r.get("keys", []), service=sid)
    return {"connection": conn}
