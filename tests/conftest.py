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


@pytest.fixture(autouse=True)
def _no_real_agent(tmp_path_factory, monkeypatch):
    """No test starts the real Claude Code or Codex: a message posted in a test would launch one on a computer where
    they are installed, on the owner's subscription, and its run would end in a later test. Here they stop at once;
    a test that follows a run puts its own fake first in PATH (fake_claude, fake_codex), ahead of these."""
    import os
    bin_dir = tmp_path_factory.mktemp("no-agent")
    for name in ("claude", "codex"):
        exe = bin_dir / name
        exe.write_text("#!/bin/sh\necho 'No real agent in the tests.' >&2\nexit 1\n")
        exe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
