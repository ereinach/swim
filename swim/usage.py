"""The usage of the subscription the agents run on.

Claude Code reports the limits of the account it runs on in its event stream
(`rate_limit_event`): how much of the five-hour and the weekly allowance is used.
The last report seen is kept in `$SWIM_HOME/usage.json` and shown in the top bar.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import store

RUNTIME = "Claude Code"


_scanned = ""  # the Swim home whose run logs were already searched for a report


def _usage_path() -> Path:
    return store.home() / "usage.json"


def record_limits(info: dict) -> dict | None:
    windows = info.get("unifiedWindows") or {}
    if not windows:  # an API key has no allowance windows
        return None
    out = {"runtime": RUNTIME, "status": info.get("status", ""), "seen": store.now(),
           "windows": {k: {"used": v.get("utilization"), "resets": v.get("resetsAt")}
                       for k, v in windows.items() if isinstance(v, dict)}}
    # Quiet (no pulse): every agent's turn reports it many times, and an announcement from outside any workspace made
    # every kept answer again (/api/state, the phone, h2h). /api/state reads it at every answer; the bar shows it then.
    store.write_atomic(_usage_path(), json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    return out


def usage() -> dict | None:
    """The last known usage of the subscription the agents run on, or None if never seen."""
    global _scanned
    found = store.read_json(_usage_path())
    if found is None and _scanned != str(store.home()):  # before the first report: look in the newest run logs, once
        _scanned = str(store.home())
        logs = sorted((p for ws in store.workspaces() for p in (Path(ws["path"]) / ".swim" / "runs").glob("*.jsonl")),
                      key=lambda p: p.stat().st_mtime, reverse=True)
        for log in logs[:5]:
            for raw in reversed(log.read_bytes().splitlines()):
                if b'"rate_limit_event"' in raw:
                    try:
                        found = record_limits(json.loads(raw).get("rate_limit_info") or {})
                    except ValueError:
                        continue
                    break
            if found:
                break
    return found
