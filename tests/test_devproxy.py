"""The dev proxy (devproxy.py): a project's dev server on this machine, reached through Swim."""
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from swim import auth, devproxy, store


class Dev(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/go":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/there")
            self.end_headers()
            return
        body = f"{self.headers['Host']}|{self.path}|{self.headers.get('Cookie', '')}".encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", "a=1")
        self.send_header("Set-Cookie", "b=2")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        data = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data[::-1])

    def log_message(self, *a):
        pass


@pytest.fixture
def dev():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Dev)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_port
    srv.shutdown()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIM_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(auth, "peek", lambda: None)
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name == "claude" else real(name, *a, **k))
    store.init()
    from swim import server
    with TestClient(server.app) as c:
        yield c


def test_ports(monkeypatch):
    monkeypatch.setenv("SWIM_PORT", "4747")
    assert devproxy.port_of("5173") == 5173
    assert devproxy.port_of("4747") == 0 and devproxy.port_of("80") == 0 and devproxy.port_of("x") == 0
    assert devproxy.split("/dev/5173/src/a.ts") == (5173, "/src/a.ts")
    assert devproxy.split("/dev/5173") == (5173, "/")
    assert devproxy.split("/dev/80/") is None and devproxy.split("/api/state") is None


def test_a_page_comes_through_as_if_asked_of_the_project(client, dev):
    r = client.get(f"/dev/{dev}/src/main.ts?x=1", headers={"Cookie": "swim_token=zzz; mine=7"})
    assert r.status_code == 200
    assert r.text == f"localhost:{dev}|/src/main.ts?x=1|mine=7"  # its Host, and no Swim cookie
    assert r.cookies["swim_dev"] == str(dev)
    assert r.headers.get_list("set-cookie")[:2] == ["a=1", "b=2"]


def test_with_the_cookie_what_swim_does_not_answer_goes_to_the_project(client, dev):
    client.cookies.set("swim_dev", str(dev))
    assert client.get("/src/main.ts").text.startswith(f"localhost:{dev}|/src/main.ts")
    assert "host" in client.get("/api/state").json()  # Swim's own routes stay Swim's
    assert "<" in client.get("/").text and f"localhost:{dev}" not in client.get("/").text  # and its page


def test_without_the_cookie_nothing_goes_there(client, dev):
    assert f"localhost:{dev}" not in client.get("/src/main.ts").text


def test_posts_and_redirects(client, dev):
    assert client.post(f"/dev/{dev}/x", content=b"abc").text == "cba"
    r = client.get(f"/dev/{dev}/go", follow_redirects=False)
    assert r.headers["location"] == "/there"


def test_nothing_listening_says_so(client):
    r = client.get("/dev/59999/")
    assert r.status_code == 502 and "Nothing listens" in r.text


def test_off_clears_the_cookie(client, dev):
    client.cookies.set("swim_dev", str(dev))
    r = client.get("/dev/off", follow_redirects=False)
    assert r.status_code == 303 and "swim_dev" in r.headers["set-cookie"] and "Max-Age=0" in r.headers["set-cookie"]


def test_an_agent_is_refused(client, dev):
    assert client.get(f"/dev/{dev}/", headers={"X-Swim-Agent": "nobody"}).status_code == 403


def test_swims_own_port_is_never_proxied(client):
    assert client.get("/dev/4747/api/state").status_code != 200 or "localhost:4747" not in client.get("/dev/4747/api/state").text


def test_a_websocket_goes_through(client, dev):
    from websockets.sync.server import serve

    def echo(conn):
        for m in conn:
            conn.send(m[::-1])
    with serve(echo, "127.0.0.1", 0) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.socket.getsockname()[1]
        with client.websocket_connect(f"/dev/{port}/hmr") as ws:
            ws.send_text("abc")
            assert ws.receive_text() == "cba"


def test_through_names_the_proxy_for_a_window_elsewhere():
    far = "https://box.tail1.ts.net"
    assert devproxy.through("http://localhost:5173/a?b=1#c", far) == far + "/dev/5173/a?b=1#c"
    assert devproxy.through("http://127.0.0.1:3000", far) == far + "/dev/3000/"
    assert devproxy.through("https://example.com/x", far) == "https://example.com/x"
    assert devproxy.through("http://localhost:5173/", "") == "http://localhost:5173/"
    assert devproxy.through("http://localhost:80/", far) == "http://localhost:80/"
