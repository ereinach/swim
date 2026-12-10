"""Signing Claude Code in from Swim.

Main runs as the `claude` command on this computer, so it uses whatever login that
command has saved. When the login is refused, the thread says so and offers a
"Sign in" button. The button runs `claude auth login`, which opens the sign-in page
in the browser of this computer. When it finishes, Swim sends one tiny prompt to
check that the login really works (`claude auth status` can say "logged in" while
the saved token is refused), then sends again the messages that failed.

On a server (private/docs/HOSTING.md) no browser opens: the page shows the link `claude auth login`
prints, and the code is pasted back. `claude setup-token` there is simpler.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading

from . import store

AUTH_RE = re.compile(
    r"failed to authenticate|authentication[_ ]failed|authentication_error|oauth (access )?token"
    r"|not logged in|invalid api key|please run /login|claude auth login", re.I)
URL_RE = re.compile(r"https://\S+")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07")
CODE_RE = re.compile(r"paste|enter (the |your )?code|authorization code", re.I)

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_state = {"status": "unknown", "detail": "", "url": "", "needs_code": False, "checked": "", "method": "", "plan": ""}


def is_auth_error(text: str = "", status: int | None = None, error: str | None = None) -> bool:
    return status == 401 or error == "authentication_failed" or bool(AUTH_RE.search(text or ""))


def state() -> dict:
    with _lock:
        return dict(_state)


def _set(**changes) -> None:
    with _lock:
        _state.update(changes)


def login(port: int, console: bool = False) -> dict:
    """Start `claude auth login` in the background. No-op if one is already waiting."""
    global _proc
    claude = shutil.which("claude")
    if not claude:
        raise ValueError("Claude Code is not installed or not on the PATH")
    with _lock:
        if _proc is not None and _proc.poll() is None:
            return dict(_state)
        cmd = [claude, "auth", "login"] + (["--console"] if console else [])
        _proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 cwd=tempfile.gettempdir(), start_new_session=True)
        _state.update(status="waiting", detail="", url="", needs_code=False)
        proc = _proc
    threading.Thread(target=_follow, args=(proc, port), daemon=True).start()
    return state()


def send_code(code: str) -> dict:
    """For the flow where the sign-in page shows a code to paste back."""
    with _lock:
        proc = _proc
    if proc is None or proc.poll() is not None or proc.stdin is None:
        raise ValueError("no sign-in is waiting for a code")
    proc.stdin.write(code.strip().encode() + b"\n")
    proc.stdin.flush()
    _set(needs_code=False, detail="Code sent. Finishing the sign-in.")
    return state()


def cancel() -> dict:
    with _lock:
        proc = _proc
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, 15)
        except (ProcessLookupError, PermissionError):
            pass
    _set(status="signed_out", detail="Sign-in cancelled.", url="", needs_code=False)
    return state()


def _follow(proc: subprocess.Popen, port: int) -> None:
    out: list[str] = []
    assert proc.stdout is not None
    for raw in iter(proc.stdout.readline, b""):
        line = ANSI_RE.sub("", raw.decode("utf-8", "replace")).strip()
        if not line:
            continue
        out.append(line)
        m = URL_RE.search(line)
        if m and not state()["url"]:
            _set(url=m.group(0).rstrip(".,)"))
        if CODE_RE.search(line):
            _set(needs_code=True)
    code = proc.wait()
    if state()["status"] != "waiting":  # cancelled
        return
    if code != 0:
        _set(status="signed_out", needs_code=False, detail="Sign-in did not finish: " + (" ".join(out[-3:]) or f"exit code {code}"))
        return
    check(port)


def check(port: int) -> dict:
    """Send one tiny prompt to see if the saved login works. On success, retry failed threads."""
    claude = shutil.which("claude")
    if not claude:
        _set(status="signed_out", detail="Claude Code is not installed or not on the PATH.", checked=store.now())
        return state()
    _set(status="checking", needs_code=False, detail="")
    try:
        p = subprocess.run([claude, "-p", "--output-format", "json"], input=b"Reply with the single word OK.",
                           capture_output=True, timeout=120, cwd=tempfile.gettempdir())
        raw = p.stdout.decode("utf-8", "replace").strip()
        try:
            res = json.loads(raw.splitlines()[-1]) if raw else {}
        except ValueError:
            res = {"is_error": True, "result": raw}
        text = str(res.get("result") or p.stderr.decode("utf-8", "replace").strip() or f"exit code {p.returncode}")
        ok = p.returncode == 0 and not res.get("is_error")
        if ok:
            _set(status="ok", detail="", url="", checked=store.now())
        elif is_auth_error(text, res.get("api_error_status")):
            _set(status="signed_out", detail=text[:300], checked=store.now())
        else:
            _set(status="error", detail=text[:300], checked=store.now())
    except subprocess.TimeoutExpired:
        _set(status="error", detail="Claude Code did not answer within two minutes.", checked=store.now())
    if state()["status"] == "ok":
        peek()  # learn the plan of the account just signed in
        from . import agent  # agent imports this module
        agent.retry_auth_failures(port)
    return state()


def peek() -> None:
    """On start: ask `claude auth status`, which is free, so a saved login shows as signed in.

    It can be wrong (see above). A refused login is still caught on the next run or check.
    """
    claude = shutil.which("claude")
    if not claude:
        return
    try:
        p = subprocess.run([claude, "auth", "status"], stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=30, cwd=tempfile.gettempdir())
        info = json.loads(p.stdout.decode("utf-8", "replace"))
        logged_in = info.get("loggedIn") is True
    except (ValueError, AttributeError, subprocess.TimeoutExpired, OSError):
        return
    with _lock:
        if logged_in:  # how it is signed in: "claude.ai" with a plan ("pro", "max"), or a Console login
            _state.update(method=str(info.get("authMethod") or ""), plan=str(info.get("subscriptionType") or ""))
        if logged_in and _state["status"] == "unknown":
            _state.update(status="ok", detail="", checked=store.now())


def mark_ok() -> None:
    """An agent run just worked, so the login works."""
    with _lock:
        if _state["status"] in ("unknown", "signed_out", "error"):
            _state.update(status="ok", detail="", url="", checked=store.now())


def mark_signed_out(detail: str) -> None:
    with _lock:
        if _state["status"] not in ("waiting", "checking"):
            _state.update(status="signed_out", detail=detail[:300])
