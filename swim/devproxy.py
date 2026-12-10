"""The dev proxy: a server a thread started on this machine, reached from the owner's screen.

When Swim runs on another machine (private/docs/HOSTING.md), a project's dev server listens on *that* machine's
localhost, and the owner's browser cannot reach it. Swim already is reachable, so it carries the traffic:

- `/dev/<port>/<path>` goes to `127.0.0.1:<port>/<path>`, HTTP and WebSocket (Vite's hot reload).
  It also leaves a cookie, `swim_dev=<port>`.
- A dev server serves root-relative paths (`/src/main.tsx`, `/@vite/client`). With that cookie, any path
  Swim has no answer for goes to the same server, so the page works without a `base` setting.
  What Swim answers itself (its own routes, its own files, `/`) stays Swim's; `/dev/off` clears the cookie.

The owner's only (server.py guards it first). Loopback only, never Swim's own port. Standard library, but
the WebSocket's two ends, which are `websockets`.
"""
from __future__ import annotations

import asyncio
import http.client
import os
from urllib.parse import quote

from fastapi.responses import PlainTextResponse, RedirectResponse, StreamingResponse
from starlette.routing import Match

COOKIE = "swim_dev"
CATCH_ALL = "/{path:path}"
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding",
       "upgrade", "host", "content-length"}
OURS = {"swim_token", COOKIE}  # cookies that are Swim's, never handed to a project
LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]"}


def port_of(text) -> int:
    """A port a project may be reached on: 1024 to 65535, and not Swim's own. 0 when it is not."""
    try:
        port = int(text)
    except (TypeError, ValueError):
        return 0
    own = int(os.environ.get("SWIM_PORT", "4747"))
    return port if 1024 <= port <= 65535 and port != own else 0


def split(path: str) -> tuple[int, str] | None:
    """`/dev/5173/src/x.ts` gives (5173, "/src/x.ts"); None when the path is not under /dev/<port>."""
    parts = path.split("/", 3)  # "", "dev", "<port>", "rest…"
    if len(parts) < 3 or parts[1] != "dev" or not port_of(parts[2]):
        return None
    return int(parts[2]), "/" + (parts[3] if len(parts) > 3 else "")


def owned(app, scope: dict, web) -> bool:
    """Whether Swim itself answers this path: one of its routes (not the catch-all), its page, one of its files."""
    path = scope["path"]
    if path in ("/", "/index.html"):
        return True
    if not path.startswith("/api/"):
        file = (web / path.lstrip("/")).resolve()
        if file.is_file() and web in file.parents:
            return True
    return any(getattr(r, "path", "") != CATCH_ALL and r.matches(scope)[0] == Match.FULL for r in app.routes)


def target(app, request, web) -> tuple[int, str, bool] | None:
    """Where a request goes if it is a project's: (port, path, sets the cookie), else None."""
    path = request.url.path
    if path == "/dev/off":
        return None
    found = split(path)
    if found:
        return found[0], found[1], True
    port = port_of(request.cookies.get(COOKIE))
    if port and not owned(app, request.scope, web):
        return port, path, False
    return None


def _headers(request, port: int) -> dict:
    """What the project is sent: the browser's headers, as if it had come to the project itself."""
    out = {}
    for key, value in request.headers.items():
        low = key.lower()
        if low in HOP or low in ("authorization", "x-swim", "x-swim-agent") or low.startswith(("tailscale-", "x-forwarded-")):
            continue
        if low == "cookie":
            kept = [c for c in value.split("; ") if c.split("=", 1)[0] not in OURS]
            if not kept:
                continue
            value = "; ".join(kept)
        elif low in ("origin", "referer"):
            rest = value.split("/", 3)[3] if value.count("/") >= 3 else ""
            value = f"http://localhost:{port}/{rest}"
        out[key] = value
    out["Host"] = f"localhost:{port}"
    return out


def _location(value: str, port: int) -> str:
    """A redirect to the project's own address is kept on the page's side (its paths are Swim's too)."""
    for host in ("localhost", "127.0.0.1"):
        head = f"http://{host}:{port}"
        if value.startswith(head):
            return value[len(head):] or "/"
    return value


async def forward(request, port: int, path: str, cookie: bool) -> object:
    """One request to the project, its answer streamed back. 502 in words when nothing listens."""
    query = f"?{request.url.query}" if request.url.query else ""
    body = await request.body()
    headers = _headers(request, port)
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        await asyncio.to_thread(conn.request, request.method, quote(path, safe="/:@!$&'()*+,;=-._~%") + query, body or None, headers)
        answer = await asyncio.to_thread(conn.getresponse)
    except OSError:
        return PlainTextResponse(f"Nothing listens on port {port} of this machine.\n"
                                 f"Start the project's dev server, then reload. /dev/off stops sending pages here.", status_code=502)

    def chunks():
        try:
            while True:
                piece = answer.read(65536)
                if not piece:
                    break
                yield piece
        finally:
            conn.close()

    response = StreamingResponse(chunks(), status_code=answer.status)
    length = answer.getheader("content-length")
    if length and request.method != "HEAD":
        response.headers["content-length"] = length
    for key, value in answer.getheaders():
        low = key.lower()
        if low in HOP or low == "content-length":
            continue
        response.headers.append(key, _location(value, port) if low == "location" else value)
    if cookie:
        response.set_cookie(COOKIE, str(port), path="/", httponly=True, samesite="lax")
    return response


def off() -> RedirectResponse:
    answer = RedirectResponse("/", status_code=303)
    answer.delete_cookie(COOKIE, path="/")
    return answer


async def tunnel(websocket, port: int, path: str) -> None:
    """A WebSocket of the page, joined to the project's (hot reload). Closed together."""
    try:
        import websockets
    except ImportError:
        await websocket.close(code=1011)
        return
    asked = [x.strip() for x in websocket.headers.get("sec-websocket-protocol", "").split(",") if x.strip()]
    query = f"?{websocket.url.query}" if websocket.url.query else ""
    try:
        upstream = await websockets.connect(f"ws://127.0.0.1:{port}{path}{query}", subprotocols=asked or None,
                                            origin=f"http://localhost:{port}", additional_headers={"Host": f"localhost:{port}"},
                                            max_size=None)
    except Exception:
        await websocket.close(code=1011)
        return
    await websocket.accept(subprotocol=upstream.subprotocol)

    async def up():
        while True:
            got = await websocket.receive()
            if got["type"] == "websocket.disconnect":
                return
            await upstream.send(got["text"] if got.get("text") is not None else got["bytes"])

    async def down():
        async for message in upstream:
            if isinstance(message, str):
                await websocket.send_text(message)
            else:
                await websocket.send_bytes(message)

    tasks = [asyncio.ensure_future(up()), asyncio.ensure_future(down())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await upstream.close()
        try:
            await websocket.close()
        except RuntimeError:
            pass


def through(url: str, origin: str) -> str:
    """The address a window on another machine loads for `url`: a local address of this machine goes through Swim
    (`origin`, as that window names it). Anything else, as it is. The same as `through` in desktop/devproxy.js."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(url)
        port = u.port
    except ValueError:
        return url
    if not origin or u.scheme not in ("http", "https") or (u.hostname or "") not in LOCAL_HOSTS and f"[{u.hostname}]" not in LOCAL_HOSTS:
        return url
    if not port_of(port):
        return url
    rest = (u.path or "/") + (f"?{u.query}" if u.query else "") + (f"#{u.fragment}" if u.fragment else "")
    return f"{origin.rstrip('/')}/dev/{port}{rest}"
