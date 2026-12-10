import socket

from swim import store, terminal, urls

from test_records import home  # noqa: F401  (the fixture)


def test_found_keeps_the_addresses_on_this_computer_once():
    out = "  ➜  Local:   http://localhost:5173/\n  ➜  Network: http://192.168.1.4:5173/\nUvicorn running on http://127.0.0.1:8000 (Press CTRL+C)\n" \
          "again http://localhost:5173/app and http://0.0.0.0:3000, https://[::1]:8443/x"
    assert urls.found(out) == ["http://localhost:5173/", "http://localhost:8000/", "http://localhost:3000/", "https://localhost:8443/"]
    assert urls.found("see https://example.com:8080/ and http://localhost.evil.com/") == []


def test_guessed_reads_the_port_a_command_names():
    assert urls.guessed("uv run uvicorn app:api --port 8000") == ["http://localhost:8000/"]
    assert urls.guessed("PORT=3000 pnpm dev") == ["http://localhost:3000/"]
    assert urls.guessed("pnpm install") == []


def test_answers_asks_the_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); s.listen()
        port = s.getsockname()[1]
        assert urls.answers(f"http://localhost:{port}/")
    assert not urls.answers(f"http://localhost:{port}/")


def test_an_address_a_server_said_is_kept_under_its_button(home, monkeypatch):
    wid = "zero"
    store.update_workspace(wid, {"shortcuts": [{"name": "Start", "command": "pnpm dev", "folder": False, "by": "Main"},
                                                {"name": "API", "command": "uvicorn api:app --port 8765", "folder": False, "by": "Main"}]})
    term = {"id": "1", "command": "pnpm dev", "name": "Start", "launch": "Start", "running": True, "shell": False}
    monkeypatch.setattr(terminal, "listing", lambda w: [term])
    monkeypatch.setattr(terminal, "output", lambda w, i: "Local: http://localhost:5199/")
    monkeypatch.setattr(urls, "answers", lambda url, wait=0.15: url.endswith(":5199/"))
    got = {x["url"]: x for x in urls.available(wid)}
    assert got["http://localhost:5199/"] | {} == {"url": "http://localhost:5199/", "label": "Start", "launch": "pnpm dev", "running": True, "up": True}
    assert got["http://localhost:8765/"]["launch"] == "uvicorn api:app --port 8765" and not got["http://localhost:8765/"]["up"]
    # stopped and forgotten by its terminals: still offered, with its button
    monkeypatch.setattr(terminal, "listing", lambda w: [])
    monkeypatch.setattr(urls, "answers", lambda url, wait=0.15: False)
    again = {x["url"]: x for x in urls.available(wid)}
    assert again["http://localhost:5199/"] == {"url": "http://localhost:5199/", "label": "Start", "launch": "pnpm dev", "running": False, "up": False}
