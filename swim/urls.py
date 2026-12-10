"""The addresses a workspace's servers answer on, for the projector's browser (its new tab and its suggestions).

A server says where it listens when it starts (`Local: http://localhost:5173/`): every terminal's output is read for
addresses on this computer, and each one is remembered under the launch button that started it, in the workspace's
`runs/urls.json`, so it is offered again once the server is stopped, with a button that starts it. A button never run
offers the port its command names (`--port 8000`, `PORT=3000`). Whether one answers is asked of its port, not guessed.
Standard library only.
"""
from __future__ import annotations

import re
import socket

from . import store, terminal

LOCAL = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1?\])(?::(\d{2,5}))?(?=[/\s'\")<>,]|$)", re.I)
PORT = re.compile(r"(?:--port[ =]|-p[ =]?|\bPORT=|:)(\d{4,5})\b")
MOST = 12  # addresses kept per button


def _file(wid: str):
    return store.state_dir(wid) / "runs" / "urls.json"


def found(text: str) -> list[str]:
    """The addresses on this computer a server's output names, in order, each once: `http://localhost:<port>/`."""
    out = []
    for m in LOCAL.finditer(text or ""):
        scheme = "https" if m.group(0).lower().startswith("https") else "http"
        url = f"{scheme}://localhost{':' + m.group(1) if m.group(1) else ''}/"
        if url not in out:
            out.append(url)
    return out


def guessed(command: str) -> list[str]:
    """The ports a command names, for a button never run yet. A step that waits (an install) names none."""
    return [f"http://localhost:{p}/" for p in dict.fromkeys(PORT.findall(command or "")) if 1024 <= int(p) <= 65535]


def answers(url: str, wait: float = 0.15) -> bool:
    """Whether something listens on the address's port, on IPv4 or IPv6 (Node's localhost is often ::1)."""
    m = re.match(r"(https?)://[^/:]+(?::(\d+))?", url)
    if not m:
        return False
    port = int(m.group(2) or (443 if m.group(1) == "https" else 80))
    for host in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=wait):
                return True
        except OSError:
            continue
    return False


def _button(shortcuts: list[dict], term: dict) -> dict | None:
    """The launch button a terminal belongs to."""
    return next((s for s in shortcuts if (term.get("launch") and s["name"] == term["launch"])
                 or s["command"] == term["command"] or s["name"] == term.get("name")), None)


def available(wid: str) -> list[dict]:
    """Each address: `url`, `label` (its button, or its command), `up` (it answers), `launch` (the command of the
    button that starts it, when there is one) and `running` (a terminal of it runs)."""
    ws = store.workspace(wid)
    cuts = terminal.shortcuts(ws)
    kept = store.read_json(_file(wid)) or {}
    seen: dict[str, dict] = {}
    changed = False
    for term in terminal.listing(wid):
        if term.get("shell"):
            continue
        try:
            urls = found(terminal.output(wid, term["id"]))
        except KeyError:
            continue
        cut = _button(cuts, term)
        label = cut["name"] if cut else term.get("name") or term["command"]
        for url in urls:
            seen.setdefault(url, {"url": url, "label": label, "launch": cut["command"] if cut else None, "running": False})
            seen[url]["running"] |= term["running"]
        if cut and urls:
            old = kept.get(cut["name"], [])
            new = (urls + [u for u in old if u not in urls])[:MOST]
            if new != old:
                kept[cut["name"]], changed = new, True
    if changed:  # only when a server named an address not kept yet: a read that writes each time would loop the page
        store.write_json(_file(wid), kept)
    for cut in cuts:
        for url in kept.get(cut["name"]) or guessed(cut["command"]):
            seen.setdefault(url, {"url": url, "label": cut["name"], "launch": cut["command"], "running": False})
    out = list(seen.values())
    for x in out:
        x["up"] = answers(x["url"])
    return sorted(out, key=lambda x: (not x["up"], x["label"].casefold(), x["url"]))
