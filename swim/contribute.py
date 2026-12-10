"""Contributions: a change to Swim made in a thread, sent back to Swim's public repository as a pull request.

Someone runs the public Swim, cloned from GitHub, and asks the agent of its own workspace for a change to Swim. The
agent works on its thread's branch as always, runs the tests, and ends its reply with a `contribute` block:

    ```contribute
    title: Archive a thread with Cmd+Shift+A

    What it changes, why, how it was tested.
    ```

Swim draws a card: the title and the text, scrubbed as a report is (`reports.scrub`), the files the branch changes
against the public main, and Open pull request. On the owner's click alone (the route refuses an agent), the server
checks the token, forks the repository to the owner's account when they have no fork, pushes the thread's branch there
(`swim-<thread id>`), and opens the pull request on `reports.REPO`. Pushed again after the branch moved, it updates the
same pull request. The token is the one reports use (`reports.KEY`): a classic token with `public_repo`, since a
fine-grained one cannot write to a public repository its owner is not a member of (GitHub's docs). Git gets it in the
one command that pushes, as a header (`-c http.extraHeader`), never on disk, never in an agent's environment, and it is
taken out of whatever git says back.

The one guard that matters (`check`): never push history that is not public. A copy of Swim may hold commits the
public repository never had (a private repository it is published from, the owner's own changes). So every commit the
push would send (on the thread's branch, not in the public main) must have been made on a thread's branch: on the
first-parent line of a `swim/<id>` branch since that branch was created (its oldest reflog entry). A commit made
anywhere else, or a change under `private/`, and nothing is offered. Standard library only.
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
import time
from pathlib import Path

from . import reports, store

BASE = "main"  # the public repository's branch a pull request goes to
CONTRIB_RE = re.compile(r"```contribute[ \t]*\n(.*?)```", re.S)
TITLE_MAX, BODY_MAX = 200, 20_000
MAX_COMMITS = 300  # more than this not in the public main: this copy is not a clone of it
SCRATCH = "refs/swim/public"  # where the public main is fetched when its commit is missing here
CLONE_RE = re.compile(r"github\.com[:/][\w.-]+/swim(?:\.git)?/?$", re.I)  # a remote that is Swim's repository or a fork


def git_url() -> str:
    """Where the public repository is read from (no token: it is public). A test points it at a folder."""
    return os.environ.get("SWIM_PUBLIC_GIT") or f"https://github.com/{reports.REPO}.git"


def _git(root: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=timeout, check=False,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})


# ------------------------------------------------------------------ is this a clone of the public Swim?

_CLONE: dict[str, tuple[float, bool]] = {}


def is_clone(path: str) -> bool:
    """Whether a workspace's folder is a clone of Swim's repository, or of a fork of it: one of its remotes is a
    GitHub repository named swim. Cheap, kept five minutes. The guard says the rest."""
    hit = _CLONE.get(path)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    ok = False
    try:
        if (Path(path) / ".git").exists():
            out = _git(Path(path), "remote", "-v", timeout=5).stdout
            ok = any(CLONE_RE.search(line.split()[1]) for line in out.splitlines() if len(line.split()) >= 2)
    except (OSError, subprocess.SubprocessError):
        pass
    _CLONE[path] = (time.time(), ok)
    return ok


# ------------------------------------------------------------------ the guard

class Refused(Exception):
    """What stops a contribution: the words to show on the card."""


_PUBLIC: dict[str, tuple[float, str]] = {}


def public_head(root: Path) -> str:
    """The public main's commit, present in this repository (fetched into a scratch ref when it is missing)."""
    url = git_url()
    hit = _PUBLIC.get(url)
    if hit and time.time() - hit[0] < 60:
        sha = hit[1]
    else:
        r = _git(root, "ls-remote", url, f"refs/heads/{BASE}", timeout=30)
        sha = (r.stdout.split() or [""])[0]
        if r.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise Refused(f"Could not read the public repository's {BASE}: {' '.join((r.stderr or '').split())[:200] or 'no answer'}")
        _PUBLIC[url] = (time.time(), sha)
    if _git(root, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
        r = _git(root, "fetch", "-q", "--no-tags", url, f"+refs/heads/{BASE}:{SCRATCH}", timeout=300)
        if r.returncode != 0:
            raise Refused(f"Could not fetch the public repository: {' '.join(r.stderr.split())[:200]}")
    return sha


def _lines(r: subprocess.CompletedProcess) -> list[str]:
    return r.stdout.split() if r.returncode == 0 else []


def _start(root: Path, branch: str) -> str:
    """The commit a thread's branch was created from: its oldest reflog entry. '' when git kept none."""
    shas = _lines(_git(root, "reflog", "show", "--format=%H", f"refs/heads/{branch}", "--"))
    return shas[-1] if shas else ""


def _made_on(root: Path, branch: str) -> set[str]:
    """The commits made on a thread's branch: its first-parent line since it was created."""
    start = _start(root, branch)
    if not start:
        return set()
    return set(_lines(_git(root, "rev-list", "--first-parent", branch, f"^{start}")))


def check(root: Path, branch: str, public: str) -> dict:
    """Whether the thread's branch may go to the public repository, and what it changes: {commits, files, sha}.
    Refused when it sends a commit no thread made, or touches private/."""
    sha = (_lines(_git(root, "rev-parse", "-q", "--verify", f"refs/heads/{branch}^{{commit}}")) or [""])[0]
    if not sha:
        raise Refused("This thread's branch is gone.")
    if _git(root, "merge-base", sha, public).returncode != 0:
        raise Refused("This copy of Swim does not share its history with the public repository: it was not cloned from it.")
    leaving = _lines(_git(root, "rev-list", sha, f"^{public}"))
    if not leaving:
        raise Refused("This thread's branch has nothing the public repository lacks.")
    if len(leaving) > MAX_COMMITS:
        raise Refused(f"This copy of Swim has {len(leaving)} commits the public repository does not have: pull first, or publish them another way.")
    left = set(leaving) - _made_on(root, branch)
    if left:  # brought in by a merge: from another thread's branch, or from elsewhere
        others = [b for b in _lines(_git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads/swim/")) if b != branch]
        for b in others:
            left -= _made_on(root, b)
            if not left:
                break
    if left:
        raise Refused(f"This copy of Swim has {len(left)} commit{'s' if len(left) > 1 else ''} the public repository does not have, "
                      "made outside a thread: pull first, or publish them another way.")
    files = [f for f in _git(root, "diff", "--name-only", f"{public}...{sha}").stdout.splitlines() if f]
    if any(f == "private" or f.startswith("private/") for f in files):
        raise Refused("This change touches private/, which is never published.")
    return {"commits": len(leaving), "files": files, "sha": sha}


def state(wid: str, tid: str) -> dict:
    """For the card: whether this thread's work may be sent, what it changes, and the token's state."""
    t = store.get_thread(wid, tid)
    out = {**reports.status(), "base": BASE}
    if not t.get("branch"):
        return {**out, "ok": False, "why": "This thread has no branch: its work is not in git."}
    root = Path(store.workspace(wid)["path"])
    try:
        return {**out, "ok": True, **check(root, t["branch"], public_head(root))}
    except Refused as exc:
        return {**out, "ok": False, "why": str(exc)}
    except (OSError, subprocess.SubprocessError) as exc:
        return {**out, "ok": False, "why": f"Git failed: {exc}"}


# ------------------------------------------------------------------ the block

def _heads(block: str) -> dict:
    lines, got = block.strip("\n").splitlines(), {}
    while lines:
        m = re.match(r"^\s*(title)\s*:\s*(.*)$", lines[0], re.I)
        if not m:
            break
        got["title"] = m.group(2).strip()
        lines.pop(0)
    got["body"] = "\n".join(lines).strip()
    return got


def parse(text: str) -> tuple[str, list[dict] | None]:
    """(text without the block, the contribution scrubbed already), None when there is none. One per reply."""
    found = [c for c in (_heads(b) for b in CONTRIB_RE.findall(text)) if c.get("title")]
    if not found:
        return text, None
    c = found[0]
    title, t1 = reports.scrub(" ".join(c["title"].split())[:TITLE_MAX])
    body, t2 = reports.scrub(c["body"][:BODY_MAX])
    taken = {k: t1.get(k, 0) + t2.get(k, 0) for k in {**t1, **t2}}
    return CONTRIB_RE.sub("", text).strip(), [{"title": title, "body": body, "taken": taken, "context": reports.context()}]


def pr_body(c: dict) -> str:
    """The pull request's text as it goes: the agent's, edited by the owner, then what Swim adds."""
    return "\n\n".join(p for p in (c.get("body", "").strip(), "---\n" + "\n".join(f"- {x}" for x in c.get("context") or [])
                                   + "\n- Made by an agent in Swim, read and sent by its owner.") if p)


# ------------------------------------------------------------------ GitHub

def _fork() -> tuple[str, str]:
    """(the owner's login, their fork of the repository), made when they have none, once GitHub answers for it."""
    login = reports._call("GET", "/user").get("login") or ""
    if not login:
        raise reports.Refused("GitHub did not say whose token this is.")
    fork = reports._call("POST", f"/repos/{reports.REPO}/forks", {}).get("full_name") or f"{login}/{reports.REPO.split('/')[-1]}"
    for _ in range(15):  # a new fork takes a few seconds to be there
        try:
            reports._call("GET", f"/repos/{fork}")
            return login, fork
        except reports.Refused:
            time.sleep(2)
    raise reports.Refused(f"GitHub is still making the fork {fork}: try again in a minute.")


def _push(root: Path, sha: str, fork: str, branch: str) -> None:
    """The thread's commit pushed to the fork. The token is in this one command only, and out of what it says."""
    tok = reports.token()
    basic = base64.b64encode(f"x-access-token:{tok}".encode()).decode()
    url = os.environ.get("SWIM_FORK_GIT") or f"https://github.com/{fork}.git"
    r = _git(root, "-c", "credential.helper=", "-c", f"http.extraHeader=Authorization: Basic {basic}",
             "push", "-q", url, f"+{sha}:refs/heads/{branch}", timeout=300)
    if r.returncode != 0:
        said = " ".join((r.stderr or r.stdout).split()).replace(tok, "<secret>").replace(basic, "<secret>")
        raise reports.Refused(f"git push to {fork} failed: {said[:300]}")


def _find(t: dict, message: int) -> dict:
    m = next((x for x in t["messages"] if x["id"] == message and x.get("contribute")), None)
    if m is None:
        raise KeyError(message)
    return m


def go(wid: str, tid: str, message: int, do: str, fields: dict) -> dict:
    """The owner's click: `open` the pull request (or update the one opened, once the branch moved), or `dismiss` it.
    What the owner edited is scrubbed again before it goes. Returns the thread."""
    if do not in ("open", "dismiss"):
        raise ValueError("Say open or dismiss.")
    t = store.get_thread(wid, tid)
    c = {**_find(t, message)["contribute"][0]}
    if c.get("dismissed"):
        raise ValueError("This contribution was not sent.")
    for f, top in (("title", TITLE_MAX), ("body", BODY_MAX)):
        if f in fields:
            c[f], _ = reports.scrub(str(fields[f])[:top])
    if do == "open":
        if not c["title"].strip():
            raise ValueError("A pull request needs a title.")
        if not reports.token():
            raise reports.Refused("Paste a GitHub token first: a classic one with the public_repo scope.")
        if not t.get("branch"):
            raise Refused("This thread has no branch: its work is not in git.")
        root = Path(store.workspace(wid)["path"])
        store.commit_work(wid, t, f"{store.agent_name(wid)}: {t['title']}")
        got = check(root, t["branch"], public_head(root))
        pr = dict(c.get("pr") or {})
        if pr and pr.get("sha") == got["sha"]:
            raise ValueError("The pull request has this branch already.")
        login, fork = (pr["fork"].split("/")[0], pr["fork"]) if pr.get("fork") else _fork()
        head = pr.get("branch") or f"swim-{tid}"
        _push(root, got["sha"], fork, head)
        text = pr_body(c)
        if pr.get("number"):
            reports._call("PATCH", f"/repos/{reports.REPO}/pulls/{int(pr['number'])}", {"title": c["title"], "body": text})
        else:
            made = reports._call("POST", f"/repos/{reports.REPO}/pulls",
                                 {"title": c["title"], "body": text, "head": f"{login}:{head}", "base": BASE})
            pr = {"number": made.get("number"), "url": made.get("html_url", "")}
        c["pr"] = {**pr, "fork": fork, "branch": head, "sha": got["sha"], "files": got["files"], "at": store.now()}
    else:
        if c.get("pr"):
            raise ValueError("The pull request is open already: close it on GitHub.")
        c["dismissed"] = True
    with store.lock:
        t = store.get_thread(wid, tid)
        m = _find(t, message)
        m["contribute"] = [c]
        if not any(m.get(k) for k in ("questions", "tradeoff", "confirm", "approve", "emails", "events", "contacts",
                                      "compare", "revise", "connect")) and all(
                r.get("issue") or r.get("dismissed") for r in m.get("reports") or []):
            t["needs_you"] = False
        store.save_thread(t)
    return t


PROMPT = """- This workspace is Swim's own code, a clone of its public repository. When the owner asks for a change to Swim (a fix, a feature), work on your branch as always, run the tests, then, besides merging, end your reply with a contribute block: Swim shows it as a card from which the owner opens a pull request on Swim's public repository, with one click of theirs; nothing goes without it. `title:` one line saying what the change does, then a blank line and, in markdown, what it changes and why, in plain words, and how you tested it. One block per reply; send it again after more work on the same change and the card updates the same pull request. The repository is public: the same rules as a report, describe Swim, never the owner's work or anything private. Swim refuses when the branch holds commits made outside a thread, or touches private/.
```contribute
title: Archive a thread with Cmd+Shift+A

**What:** a shortcut in the thread page that archives the thread on screen.
**Why:** …
**Tested:** `uv run pytest tests/test_shortcuts.py` passes; tried in the browser.
```"""


def prompt(ws: dict) -> str:
    """Told only to the agents of a workspace that is a clone of the public Swim."""
    try:
        return PROMPT if ws.get("path") and is_clone(str(ws["path"])) else ""
    except Exception:
        return ""
