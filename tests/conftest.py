import pytest


@pytest.fixture(autouse=True)
def _no_titles(request, monkeypatch):
    """A thread is named after its first reply, in the background: not in tests about something else."""
    if request.module.__name__ != "test_titles":
        from swim import titles
        monkeypatch.setattr(titles, "AT", ())


@pytest.fixture(autouse=True)
def _no_server_browser(request, monkeypatch):
    """The server's own browser (headless.py) is never started by a test about something else, even where it is
    installed: only a test marked `browser` gets the real one."""
    if not request.node.get_closest_marker("browser"):
        from swim import headless
        monkeypatch.setattr(headless, "ready", lambda: False)
