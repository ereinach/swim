"""Check a connection: start its MCP server as an agent would, and ask it for its tools.

The answer is the tools' names, or what went wrong, written for the owner: a program that is not
installed, a key the server refuses, a server that wants a sign-in, nothing at the address. A local
server is started with the keys it is given in a workspace's runs (the global ones here) and stopped
once it has answered. Standard library only.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import settings

TIMEOUT = 90  # a first `npx -y` downloads the server before it answers
HELLO = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "swim", "version": "1"}}


def check(cid: str) -> dict:
    """{"ok": True, "tools": [names]} or {"ok": False, "error": "…"}."""
    conn = next((c for c in settings.connections() if c["id"] == cid), None)
    if conn is None:
        raise ValueError("no such connection")
    try:
        tools = _local(conn) if conn.get("command") else _remote(conn)
    except Failed as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "tools": sorted(t.get("name", "") for t in tools)}


class Failed(Exception):
    """The server could not be reached or did not answer. The message is written for the owner."""


def _msg(mid: int | None, method: str, params: dict | None = None) -> dict:
    out = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    return out if mid is None else {**out, "id": mid}


def _result(reply: dict) -> dict:
    if "error" in reply:
        raise Failed(f"The server answered with an error: {(reply['error'] or {}).get('message', reply['error'])}")
    return reply.get("result") or {}


# ------------------------------------------------------------------ local

def _local(conn: dict) -> list[dict]:
    if settings.missing(conn):
        raise Failed(f"{conn['command']} is not installed on this computer, or not on its PATH.")
    entry = settings._local(conn, settings._read_keys(settings._global_secrets()))
    try:
        proc = subprocess.Popen([entry["command"], *entry["args"]], env={**os.environ, **entry["env"]},
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
    except OSError as exc:
        raise Failed(f"Could not start {conn['command']}: {exc.strerror or exc}")
    lines, err = queue.Queue(), []
    threading.Thread(target=lambda: [lines.put(x) for x in proc.stdout] + [lines.put(None)], daemon=True).start()
    threading.Thread(target=lambda: [err.append(x) for x in proc.stderr], daemon=True).start()
    deadline = time.monotonic() + TIMEOUT

    def ask(mid: int, method: str) -> dict:
        proc.stdin.write(json.dumps(_msg(mid, method, HELLO if method == "initialize" else None)) + "\n")
        proc.stdin.flush()
        while True:
            try:
                line = lines.get(timeout=max(0.1, deadline - time.monotonic()))
            except queue.Empty:
                raise Failed(f"No answer after {TIMEOUT} seconds.{_tail(err)}")
            if line is None:
                time.sleep(0.2)  # let stderr be read to the end
                raise Failed(f"The server stopped before answering.{_tail(err)}")
            try:
                reply = json.loads(line)
            except ValueError:
                continue  # a server that prints something else on stdout
            if isinstance(reply, dict) and reply.get("id") == mid:
                return _result(reply)

    try:
        ask(1, "initialize")
        proc.stdin.write(json.dumps(_msg(None, "notifications/initialized")) + "\n")
        return ask(2, "tools/list").get("tools", [])
    except (BrokenPipeError, OSError):
        raise Failed(f"The server stopped before answering.{_tail(err)}")
    finally:
        proc.kill()
        proc.wait()


def _tail(err: list[str]) -> str:
    text = "".join(err).strip()
    return f" It said: {text[-400:]}" if text else ""


# ----------------------------------------------------------------- remote

def _remote(conn: dict) -> list[dict]:
    key = settings._read_keys(settings._global_secrets()).get(conn.get("key") or "", "")
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    def post(mid: int | None, method: str) -> dict:
        req = urllib.request.Request(conn["url"], method="POST", headers=headers,
                                     data=json.dumps(_msg(mid, method, HELLO if method == "initialize" else None)).encode())
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
                if res.headers.get("Mcp-Session-Id"):
                    headers["Mcp-Session-Id"] = res.headers["Mcp-Session-Id"]
                body = res.read().decode("utf-8", "replace")
                kind = res.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise Failed("The server refused the key. Check its value under Keys." if key else
                             "The server wants a sign-in. Give it a key, or wait for sign-ins (OAuth) in Swim.")
            if exc.code == 404:
                raise Failed("Nothing at that address: check its path (often it ends in /mcp).")
            raise Failed(f"The server answered {exc.code} {exc.reason}.")
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise Failed(f"Nothing answers at {conn['url']}: {reason}. Is the server (or the app that runs it) on?")
        if mid is None:
            return {}
        for reply in _replies(body, kind):
            if isinstance(reply, dict) and reply.get("id") == mid:
                return _result(reply)
        raise Failed("The address answered, but not as an MCP server.")

    post(1, "initialize")
    post(None, "notifications/initialized")
    return post(2, "tools/list").get("tools", [])


def _replies(body: str, kind: str) -> list:
    """The JSON messages of a reply: the body itself, or the `data:` lines of an event stream."""
    chunks = [ln[5:].strip() for ln in body.splitlines() if ln.startswith("data:")] if "event-stream" in kind else [body]
    out = []
    for c in chunks:
        try:
            out.append(json.loads(c))
        except ValueError:
            pass
    return out
